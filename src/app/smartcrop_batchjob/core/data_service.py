"""Business logic for transforming batch job output rows."""

from __future__ import annotations

import re
import uuid
from typing import Iterable, List, Tuple

from src.app.smartcrop_batchjob.common.models import BatchJobConfig, OutputFileRow
from src.app.smartcrop_batchjob.core.data_access import BatchJobDataAccess
from src.core.log import logger


class BatchJobDataService:
    """Transforms raw database rows into CSV-ready objects."""

    def __init__(self, config: BatchJobConfig, data_access: BatchJobDataAccess) -> None:
        """Initialise the data service.

        Args:
            config: Runtime configuration.
            data_access: Database access component.
        """

        self._config = config
        self._data_access = data_access

    async def collect_rows(self) -> Tuple[List[OutputFileRow], List[int]]:
        """Collect rows to be exported and the corresponding image IDs.

        Returns:
            Tuple containing a list of `OutputFileRow` and the unique image IDs that were processed.
        """

        raw_records = await self._data_access.fetch_output_rows()
        if not raw_records:
            logger.log_agnostic(level="INFO", message="No records available for SmartCrop batch job.")
            return [], []

        processed_rows: List[OutputFileRow] = []
        image_ids: List[int] = []

        for row in raw_records:
            image_id = int(row["imageid"])
            image_file_name = self._generate_filename(row.get("image_file_name"))
            image_type_id = str(row.get("image_type_id") or "")
            image_type = row.get("imagetype") or ""

            if image_type_id in ("", "0"):
                resolved = await self._data_access.resolve_missing_image_type(image_id, int(row["link_object_id"]))
                if resolved:
                    image_type_id, image_type = resolved
                    logger.log_agnostic(
                        level="INFO",
                        message=(
                            "Resolved missing image type during batch preparation | "
                            f"image_id={image_id}, program_id={int(row['link_object_id'])}, "
                            f"image_type_id={image_type_id}"
                        ),
                    )

            processed_rows.append(
                OutputFileRow(
                    image_file_path=self._rewrite_url(row.get("aspectsimageurl") or ""),
                    image_file_name=image_file_name,
                    image_type=image_type,
                    image_type_id=image_type_id,
                    rights_id=str(row.get("rights_id") or ""),
                    link_object_id=str(row.get("link_object_id") or ""),
                    link_object_name=row.get("link_object_name") or "",
                    link_object_type="Program",
                    image_notes=self._sanitize_notes(row.get("image_notes")),
                    image_language=str(row.get("imagelanguage") or ""),
                    image_id=image_id,
                )
            )
            image_ids.append(image_id)

        logger.log_agnostic(
            level="INFO",
            message=f"Prepared SmartCrop batch job rows | row_count={len(processed_rows)}",
        )
        return processed_rows, image_ids

    @staticmethod
    def _generate_filename(original_name: str | None) -> str:
        """Generate a deterministic file name compatible with the legacy job.

        Args:
            original_name: Original file name from the database (may be None).

        Returns:
            Sanitised file name with UUID suffix.
        """

        if not original_name:
            return ""

        stem, dot, extension = original_name.rpartition(".")
        stem = stem or original_name
        extension = extension if dot else ""

        sanitized = re.sub(r"\s+", "_", stem)
        suffix = uuid.uuid4().hex[16:]
        if extension:
            return f"{sanitized}_{suffix}.{extension}"
        return f"{sanitized}_{suffix}"

    def _rewrite_url(self, url: str) -> str:
        """Rewrite S3 URLs to CloudFront URLs using configuration.

        Args:
            url: Original S3 URL.

        Returns:
            URL mapped to CloudFront when possible.
        """

        return (
            url.replace(self._config.origin_base_url, self._config.rewrite_base_url)
            if url
            else url
        )

    @staticmethod
    def _sanitize_notes(notes: str | None) -> str:
        """Ensure notes field has a default value.

        Args:
            notes: Source image notes value.

        Returns:
            Notes value with fallback applied.
        """

        value = (notes or "").strip()
        return value or "Images sourced by Straive"
