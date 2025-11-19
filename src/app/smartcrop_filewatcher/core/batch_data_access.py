"""Data access layer for the SmartCrop batch export workflow."""

from __future__ import annotations

from typing import List

import pandas as pd

from src.common.exceptions import OperationalError
from src.core.log import logger
from src.db.postgresql.postgresql import postgresql_obj__xperi_db as pg

from .batch_job_config import BatchJobSettings


class BatchDataAccess:
    """Encapsulates SQL used by the batch job to read and mutate records."""

    def __init__(self, settings: BatchJobSettings | None = None) -> None:
        """Initialise the data access layer.

        Args:
            settings: Pre-loaded batch job configuration.
        """
        self.settings = settings or BatchJobSettings.load()

    def get_batch_output_list(self) -> pd.DataFrame:
        """Fetch rows eligible for export, mirroring `DataAccess.GetBatchOutputList`.

        Returns:
            pandas.DataFrame: Ordered rows from the output view.

        Raises:
            OperationalError: If the query fails.
        """
        try:
            query = (
                "SELECT imageid, aspectsimageurl, image_file_name, image_type_id, rights_id, "
                "link_object_id, link_object_name, link_object_type, image_notes, imagetype, "
                "imagelanguage "
                f"FROM {self.settings.view_name} "
                "ORDER BY imageid"
            )
            result = pg.execute_query(query)
            if result is None or result.empty:
                if self._qa_override_active():
                    self.operator_rejected()
                return pd.DataFrame()

            if len(result.index) > self.settings.rows_restriction:
                result = self._row_restriction(result)

            return result.reset_index(drop=True)
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"Failed to load batch rows: {exc}")
            raise OperationalError(
                "Failed to load batch export rows",
                details={"error": str(exc)},
            ) from exc

    def save_file_name(self, full_file_name: str, image_ids: List[int]) -> bool:
        """Persist exported CSV name to `programimage`, equivalent to `SaveFileName`.

        Args:
            full_file_name: Final CSV file name stored alongside images.
            image_ids: Collection of processed `programimage` identifiers.

        Returns:
            bool: True when the update succeeds.
        """
        if not image_ids:
            logger.log_agnostic("INFO", "save_file_name called with empty image_id list")
            return False

        try:
            default_status = 3
            if self._qa_override_active():
                default_status = 2
                self.operator_rejected()

            ids = sorted({int(image_id) for image_id in image_ids})
            ids_sql = ", ".join(str(image_id) for image_id in ids)
            query = (
                f"UPDATE {self.settings.programimage_table} "
                "SET image_file_name = :file_name, status = 4, datemodified = now() "
                f"WHERE id IN ({ids_sql}) "
                "AND status = :default_status "
                "AND currentstate = 0 "
                "AND image_file_name IS NOT NULL"
            )
            pg.execute_query(query, {"file_name": full_file_name, "default_status": default_status})
            return True
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"Failed to update programimage filenames: {exc}")
            return False

    def operator_rejected(self) -> bool:
        """Update QA rejected rows, replicating `OperatorRejected`.

        Returns:
            bool: True when the update executes without error.
        """
        try:
            query = (
                f"UPDATE {self.settings.programimage_table} "
                "SET status = 5, currentstate = 99, datemodified = now() "
                "WHERE status = 1 AND currentstate = 99"
            )
            pg.execute_query(query)
            return True
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"Failed to mark operator rejected rows: {exc}")
            return False

    def get_image_type_id_and_update_program(self, image_id: int, program_id: int) -> List[str]:
        """Match the original logic of `GetImgTypeIDandUpdatePgmID`.

        Args:
            image_id: Identifier from programimage.
            program_id: Associated program identifier.

        Returns:
            list[str]: Image type identifier and friendly name, if resolved.
        """
        try:
            query = (
                f"SELECT image_type_id FROM {self.settings.programimage_table} "
                "WHERE id = :image_id AND link_object_id = :program_id "
                "LIMIT 1"
            )
            result = pg.execute_query(query, {"image_id": image_id, "program_id": program_id})
            if result is None or result.empty:
                return []
            image_type_id = int(result.iloc[0]["image_type_id"])

            update_query = (
                f"UPDATE {self.settings.aspectratio_table} "
                "SET image_type_id = :image_type_id, datemodified = now() "
                "WHERE programid = :program_id "
                "AND imageid = :image_id "
                "AND image_type_id = 0"
            )
            pg.execute_query(
                update_query,
                {"image_type_id": image_type_id, "program_id": program_id, "image_id": image_id},
            )

            title_query = (
                f"SELECT title FROM {self.settings.imagetype_table} "
                "WHERE id = :image_type_id LIMIT 1"
            )
            title_result = pg.execute_query(title_query, {"image_type_id": image_type_id})
            image_type_title = ""
            if title_result is not None and not title_result.empty:
                image_type_title = str(title_result.iloc[0]["title"])

            return [str(image_type_id), image_type_title]
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"Failed to resolve image type: {exc}")
            return []

    def _qa_override_active(self) -> bool:
        """Check whether QA override (`role.status`) is active.

        Returns:
            bool: True when QA override is active.
        """
        try:
            query = (
                f"SELECT status FROM {self.settings.role_table} "
                "WHERE role = :role_name LIMIT 1"
            )
            result = pg.execute_query(query, {"role_name": "qa"})
            if result is None or result.empty:
                return False
            status = str(result.iloc[0]["status"] or "").lower()
            return status == "active"
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"Failed to check QA status: {exc}")
            return False

    def _row_restriction(self, dataframe: pd.DataFrame) -> pd.DataFrame:
        """Mirror the .NET row restriction behaviour using pandas operations.

        Args:
            dataframe (pd.DataFrame): Source data prior to restriction.

        Returns:
            pd.DataFrame: Trimmed dataframe adhering to the configured restriction.
        """
        sorted_df = dataframe.sort_values("imageid", ascending=True)
        head_df = sorted_df.head(self.settings.rows_restriction).copy()
        tail_df = sorted_df.iloc[self.settings.rows_restriction :]
        duplicate_ids = tail_df.head(10)["imageid"].dropna().unique().tolist()
        if duplicate_ids:
            head_df = head_df[~head_df["imageid"].isin(duplicate_ids)]
        return head_df
