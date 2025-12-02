"""CSV helper utilities for the SmartCrop batch job."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterable, Sequence

from src.app.smartcrop_batchjob.common.models import OutputFileRow
from src.core.log import logger


def write_output_csv(filepath: Path, rows: Iterable[OutputFileRow]) -> None:
    """Write batch job output rows to a CSV file.

    Args:
        filepath: Absolute file path where the CSV should be written.
        rows: Iterable of output rows ordered as they should appear.
    """

    filepath.parent.mkdir(parents=True, exist_ok=True)
    rows_written = 0
    try:
        with filepath.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(
                [
                    "image_file_path",
                    "image_file_name",
                    "image_type",
                    "image_type_id",
                    "rights_id",
                    "link_object_id",
                    "link_object_name",
                    "link_object_type",
                    "image_notes",
                    "is_home_team",
                    "provider_id",
                    "cosmo_parent_image_id",
                    "parent_image_file_path",
                    "child_image_aspect_ratio_id",
                    "child_file_crop_left",
                    "child_file_crop_top",
                    "child_alteration_type_id",
                    "image_language",
                ]
            )
            for row in rows:
                writer.writerow(
                    [
                        row.image_file_path,
                        row.image_file_name,
                        row.image_type,
                        row.image_type_id,
                        row.rights_id,
                        row.link_object_id,
                        row.link_object_name,
                        row.link_object_type,
                        row.image_notes,
                        row.is_home_team,
                        row.provider_id,
                        row.cosmo_parent_image_id,
                        row.parent_image_file_path,
                        row.child_image_aspect_ratio_id,
                        row.child_file_crop_left,
                        row.child_file_crop_top,
                        row.child_alteration_type_id,
                        row.image_language,
                    ]
                )
                rows_written += 1
        logger.log_agnostic(
            level="INFO",
            message=(
                "CSV export completed for SmartCrop batch job | "
                f"path={filepath}, row_count={rows_written}"
            ),
        )
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Failed to write SmartCrop batch CSV | path={filepath}, error={exc}",
        )
        raise
