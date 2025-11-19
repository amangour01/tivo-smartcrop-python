"""Database access layer for the SmartCrop batch job."""

from __future__ import annotations

from typing import Iterable, List, Optional

from sqlalchemy import text

from src.app.smartcrop_batchjob.common.models import BatchJobConfig
from src.core.log import logger
from src.db.postgresql.postgresql import postgresql_obj__xperi_db as pg


class BatchJobDataAccess:
    """Encapsulates all database calls required by the batch job."""

    def __init__(self, config: BatchJobConfig) -> None:
        """Initialise the data access component.

        Args:
            config: Runtime configuration for table and view names.
        """

        self._config = config
        self._db = pg

    async def fetch_output_rows(self) -> List[dict]:
        """Fetch eligible rows from the output view.

        Returns:
            List of rows ordered by `imageid`.
        """

        query = f"SELECT * FROM {self._config.view_name} ORDER BY imageid;"
        df = await self._db.execute_query_async(query)
        records = [] if df is None or df.empty else df.to_dict(orient="records")

        if not records:
            await self._maybe_process_operator_rejected()
            return []

        return self._apply_row_restriction(records)

    async def update_output_filenames(self, filename: str, image_ids: Iterable[int]) -> None:
        """Persist the generated CSV filename for processed program images.

        Args:
            filename: The CSV file name that was uploaded.
            image_ids: Collection of `programimage.id` values to update.
        """

        ids = list(set(image_ids))
        if not ids:
            return

        default_status = 3
        if await self._is_qa_active():
            default_status = 2
            await self._mark_operator_rejected()

        id_list = ", ".join(str(i) for i in ids)
        query = (
            f"UPDATE {self._config.programimage_table} "
            "SET image_file_name = :filename, status = 4, datemodified = NOW() "
            f"WHERE id IN ({id_list}) "
            "AND status = :default_status AND currentstate = 0 "
            "AND image_file_name IS NOT NULL;"
        )
        await self._db.execute_query_async(query, {"filename": filename, "default_status": default_status})

    async def resolve_missing_image_type(self, image_id: int, program_id: int) -> Optional[tuple[str, str]]:
        """Resolve missing image type IDs for aspect ratio rows.

        Args:
            image_id: Program image ID.
            program_id: Link object/program identifier.

        Returns:
            Tuple of `(image_type_id, image_type_title)` when found, else None.
        """

        program_query = text(
            f"""
            SELECT image_type_id
            FROM {self._config.programimage_table}
            WHERE id = :image_id AND link_object_id = :program_id;
            """
        )
        program_df = await self._db.execute_query_async(program_query, {"image_id": image_id, "program_id": program_id})
        program_rows = [] if program_df is None or program_df.empty else program_df.to_dict(orient="records")
        if not program_rows:
            return None

        image_type_id = program_rows[0]["image_type_id"]
        if not image_type_id:
            return None

        await self._db.execute_query_async(
            text(
                f"""
                UPDATE {self._config.aspectratio_table}
                SET image_type_id = :image_type_id
                WHERE programid = :program_id AND imageid = :image_id AND image_type_id = 0;
                """
            ),
            {"image_type_id": image_type_id, "program_id": program_id, "image_id": image_id},
        )

        lookup_df = await self._db.execute_query_async(
            text(
                f"""
                SELECT title
                FROM {self._config.imagetype_table}
                WHERE id = :image_type_id;
                """
            ),
            {"image_type_id": image_type_id},
        )
        lookup_rows = [] if lookup_df is None or lookup_df.empty else lookup_df.to_dict(orient="records")
        if not lookup_rows:
            return None

        return str(image_type_id), lookup_rows[0]["title"]

    def _apply_row_restriction(self, records: List[dict]) -> List[dict]:
        """Apply the legacy row restriction logic to mirror .NET behaviour.

        Args:
            records: Raw rows sorted by `imageid`.

        Returns:
            Filtered subset conforming to the configured limit.
        """

        if len(records) <= self._config.rows_restriction:
            return records

        primary_slice = records[: self._config.rows_restriction]
        next_slice = records[self._config.rows_restriction : self._config.rows_restriction + 10]
        duplicate_ids = {row["imageid"] for row in next_slice}
        filtered = [row for row in primary_slice if row["imageid"] not in duplicate_ids]
        return filtered

    async def _maybe_process_operator_rejected(self) -> None:
        """Trigger operator rejected handling when QA is active and no rows were returned."""

        if await self._is_qa_active():
            await self._mark_operator_rejected()

    async def _is_qa_active(self) -> bool:
        """Return whether QA queue disabling is active.

        Returns:
            True when the `qa` role is marked active; otherwise False.
        """

        query = text(
            f"""
            SELECT status
            FROM {self._config.role_table}
            WHERE rolename = 'qa';
            """
        )
        df = await self._db.execute_query_async(query)
        rows = [] if df is None or df.empty else df.to_dict(orient="records")
        if not rows:
            return False
        return str(rows[0]["status"]).lower() == "active"

    async def _mark_operator_rejected(self) -> None:
        """Update operator rejected statuses to match legacy behaviour."""

        await self._db.execute_query_async(
            text(
                f"""
                UPDATE {self._config.programimage_table}
                SET status = 5, currentstate = 99, datemodified = NOW()
                WHERE status = 1 AND currentstate = 99;
                """
            )
        )
