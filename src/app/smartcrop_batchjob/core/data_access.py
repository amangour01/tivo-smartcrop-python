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
            config: Runtime configuration for batch job behaviour.
        """

        self._config = config
        self._db = pg

    async def fetch_output_rows(self) -> List[dict]:
        """Fetch eligible rows from the output view.
        Fetch all images those are operator approved(status=2,current_state=0) and pending CSV export.

        Returns:
            List of rows ordered by `imageid`.
        """

        query = "SELECT * FROM view_smartcrop_outputfile ORDER BY imageid;"
        try:
            df = await self._db.execute_query_async(query)
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic(
                level="ERROR",
                message=f"Failed to fetch SmartCrop batch output rows | error={exc}",
            )
            raise
        records = [] if df is None or df.empty else df.to_dict(orient="records")

        if not records:
            await self._maybe_process_operator_rejected()
            return []

        logger.log_agnostic(
            level="INFO",
            message=f"Fetched SmartCrop batch output rows | row_count={len(records)}",
        )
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
            "UPDATE smartcrop_programimage "
            "SET image_file_name = :filename, status = 4, datemodified = NOW() "
            f"WHERE id IN ({id_list}) "
            "AND status = :default_status AND currentstate = 0 "
            "AND image_file_name IS NOT NULL;"
        )
        try:
            await self._db.execute_query_async(query, {"filename": filename, "default_status": default_status})
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic(
                level="ERROR",
                message=(
                    "Failed to update SmartCrop batch output filenames | "
                    f"image_id_count={len(ids)}, error={exc}"
                ),
            )
            raise
        logger.log_agnostic(
            level="INFO",
            message=(
                "Updated SmartCrop batch output filenames | "
                f"image_id_count={len(ids)}, filename={filename}"
            ),
        )

    async def resolve_missing_image_type(self, image_id: int, program_id: int) -> Optional[tuple[str, str]]:
        """Resolve missing image type IDs for aspect ratio rows.

        Args:
            image_id: Program image ID.
            program_id: Link object/program identifier.

        Returns:
            Tuple of `(image_type_id, image_type_title)` when found, else None.
        """

        program_query = text(
            """
            SELECT image_type_id
            FROM smartcrop_programimage
            WHERE id = :image_id AND link_object_id = :program_id;
            """
        )
        try:
            program_df = await self._db.execute_query_async(
                program_query, {"image_id": image_id, "program_id": program_id}
            )
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic(
                level="ERROR",
                message=(
                    "Failed to load program image for type resolution | "
                    f"image_id={image_id}, program_id={program_id}, error={exc}"
                ),
            )
            raise
        program_rows = [] if program_df is None or program_df.empty else program_df.to_dict(orient="records")
        if not program_rows:
            return None

        image_type_id = program_rows[0]["image_type_id"]
        if not image_type_id:
            return None

        try:
            await self._db.execute_query_async(
                text(
                    """
                    UPDATE smartcrop_aspectratioimages
                    SET image_type_id = :image_type_id
                    WHERE programid = :program_id AND imageid = :image_id AND image_type_id = 0;
                    """
                ),
                {"image_type_id": image_type_id, "program_id": program_id, "image_id": image_id},
            )

            lookup_df = await self._db.execute_query_async(
                text(
                    """
                    SELECT title
                    FROM smartcrop_imagetype_lookup
                    WHERE id = :image_type_id;
                    """
                ),
                {"image_type_id": image_type_id},
            )
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic(
                level="ERROR",
                message=(
                    "Failed to update or lookup image type during batch processing | "
                    f"image_id={image_id}, program_id={program_id}, error={exc}"
                ),
            )
            raise
        lookup_rows = [] if lookup_df is None or lookup_df.empty else lookup_df.to_dict(orient="records")
        if not lookup_rows:
            return None

        resolved = (str(image_type_id), lookup_rows[0]["title"])
        logger.log_agnostic(
            level="INFO",
            message=(
                "Resolved image type information for SmartCrop batch job | "
                f"image_id={image_id}, program_id={program_id}, image_type_id={resolved[0]}"
            ),
        )
        return resolved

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
            """
            SELECT status
            FROM smartcrop_role
            WHERE role = 'qa';
            """
        )
        try:
            df = await self._db.execute_query_async(query)
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic(
                level="ERROR",
                message=f"Failed to resolve QA active status for SmartCrop batch job | error={exc}",
            )
            raise
        rows = [] if df is None or df.empty else df.to_dict(orient="records")
        if not rows:
            return False
        active = str(rows[0]["status"]).lower() == "active"
        logger.log_agnostic(
            level="INFO",
            message=f"Evaluated QA active status for SmartCrop batch job | active={active}",
        )
        return active

    async def _mark_operator_rejected(self) -> None:
        """Update operator rejected statuses to match legacy behaviour."""

        try:
            await self._db.execute_query_async(
                text(
                    """
                    UPDATE smartcrop_programimage
                    SET status = 5, currentstate = 99, datemodified = NOW()
                    WHERE status = 1 AND currentstate = 99;
                    """
                )
            )
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic(
                level="ERROR",
                message=f"Failed to mark operator rejected program images | error={exc}",
            )
            raise
        logger.log_agnostic(
            level="INFO",
            message="Marked operator rejected program images during batch job run",
        )
