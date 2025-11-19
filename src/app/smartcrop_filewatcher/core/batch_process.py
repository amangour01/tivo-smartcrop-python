"""High-level batch process that orchestrates CSV generation and transport."""

from __future__ import annotations

import csv
import os
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import List

from src.core.log import logger

from ..common.models import OutputFileModel
from .batch_data_service import BatchDataService
from .batch_job_config import BatchJobSettings
from .batch_transports import BatchFTPService, BatchS3Service


CSV_HEADERS = [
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


class BatchProcess:
    """Main entry point that mirrors the .NET `BatchProcess.Run` method."""

    def __init__(
        self,
        data_service: BatchDataService | None = None,
        ftp_service: BatchFTPService | None = None,
        s3_service: BatchS3Service | None = None,
        settings: BatchJobSettings | None = None,
    ) -> None:
        """Initialise the process with dependencies.

        Args:
            data_service (BatchDataService | None): Optional data service override.
            ftp_service (BatchFTPService | None): Optional FTP transport override.
            s3_service (BatchS3Service | None): Optional S3 transport override.
            settings (BatchJobSettings | None): Optional preloaded configuration.
        """
        self.settings = settings or BatchJobSettings.load()
        self.data_service = data_service or BatchDataService(settings=self.settings)
        self.ftp_service = ftp_service or BatchFTPService(settings=self.settings)
        self.s3_service = s3_service or BatchS3Service(settings=self.settings)

    async def run(self) -> dict:
        """Execute the batch job end-to-end.

        Returns:
            dict: Execution status and metadata.
        """
        logger.log_agnostic("INFO", "Starting SmartCrop batch process")
        rows = await self.data_service.read_data()
        if not rows:
            logger.log_agnostic("INFO", "No rows available for SmartCrop batch export")
            return {"status": "no_records"}

        image_ids = sorted({row.image_id for row in rows if row.image_id is not None})
        file_path, file_name = self._create_csv(rows)
        if not file_path:
            return {"status": "csv_generation_failed"}

        uploaded = self._upload(Path(file_path))
        if not uploaded:
            return {"status": "upload_failed", "file_path": file_path}

        self.data_service.update_file_name(file_name, image_ids)
        self._cleanup(Path(file_path))

        logger.log_agnostic(
            "INFO",
            f"SmartCrop batch process completed; exported {len(rows)} rows to {file_name}",
        )
        return {"status": "success", "rows": len(rows), "file_name": file_name}

    def _create_csv(self, rows: List[OutputFileModel]) -> tuple[str, str]:
        """Create the CSV file and return the path plus file name.

        Args:
            rows (List[OutputFileModel]): Manifest rows to serialise.

        Returns:
            tuple[str, str]: File path and file name.
        """
        timestamp = datetime.utcnow().strftime("%d%m%Y%H%M%S")
        base_name = (self.settings.download_csv_file_name or "TivoBatchFile").strip()
        if base_name:
            file_name = f"{base_name}_{timestamp}.csv"
        else:
            file_name = f"TivoBatchFile_{timestamp}.csv"

        file_path = self.settings.output_directory / file_name
        try:
            with open(file_path, "w", newline="", encoding="utf-8") as csv_file:
                writer = csv.DictWriter(csv_file, fieldnames=CSV_HEADERS, extrasaction="ignore")
                writer.writeheader()
                for model in rows:
                    payload = self._model_to_row(model)
                    writer.writerow(payload)
            logger.log_agnostic("INFO", f"CSV manifest created at {file_path}")
            return str(file_path), file_name
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"Failed to create CSV manifest: {exc}")
            return "", ""

    def _upload(self, file_path: Path) -> bool:
        """Send the file to its destination based on configuration.

        Args:
            file_path (Path): Path to the generated CSV file.

        Returns:
            bool: True when upload succeeds.
        """
        if self.settings.s3_access:
            return self.s3_service.upload(file_path)

        if self.settings.is_proxy:
            logger.log_agnostic(
                "WARNING",
                "Proxy uploads are not implemented; attempting direct SFTP connection",
            )
        return self.ftp_service.upload(file_path)

    @staticmethod
    def _cleanup(file_path: Path) -> None:
        """Remove the locally staged file if it still exists.

        Args:
            file_path (Path): Path to the generated CSV file.
        """
        try:
            if file_path.exists():
                file_path.unlink()
                logger.log_agnostic("INFO", f"Removed local manifest {file_path}")
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"Failed to delete file {file_path}: {exc}")

    @staticmethod
    def _model_to_row(model: OutputFileModel) -> dict:
        """Convert an OutputFileModel into a CSV row dictionary.

        Args:
            model (OutputFileModel): Dataclass instance describing the row.

        Returns:
            dict: Dictionary aligned to CSV headers.
        """
        data = asdict(model)
        data.pop("image_id", None)
        for key, value in list(data.items()):
            if value is None:
                data[key] = ""
        return data
