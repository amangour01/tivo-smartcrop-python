"""Orchestrator for the SmartCrop batch job."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import List, Sequence

from src.app.smartcrop_batchjob.common.models import BatchJobConfig, OutputFileRow
from src.app.smartcrop_batchjob.core.data_access import BatchJobDataAccess
from src.app.smartcrop_batchjob.core.data_service import BatchJobDataService
from src.app.smartcrop_batchjob.core.transfer import S3TransferService, SftpTransferService
from src.app.smartcrop_batchjob.utils.csv_utils import write_output_csv
from src.core.log import logger
from src.settings.config import app_settings


class BatchJobRunner:
    """Coordinates data extraction, CSV generation, and file transfer."""

    def __init__(self) -> None:
        """Initialise the runner with application settings."""

        cfg = app_settings["smartcrop_filewatcher_batchjob"]
        cdn_cfg = app_settings.get("smartcrop_service", {}).get("cdn", {})

        self._config = BatchJobConfig(
            local_directory=cfg["output_directory"],
            download_csv_file_name=cfg["download_csv_file_name"],
            rows_restriction=int(cfg["rows_restriction"]),
            s3_access=cfg["s3_access"].upper() == "Y",
            is_proxy=cfg["is_proxy"].upper() == "Y",
            origin_base_url=cdn_cfg.get("origin_base_url", ""),
            rewrite_base_url=cdn_cfg.get("rewrite_base_url", ""),
            view_name=cfg["view_name"],
            programimage_table=cfg["programimage_table"],
            aspectratio_table=cfg["aspectratio_table"],
            imagetype_table=cfg["imagetype_table"],
            role_table=cfg["role_table"],
        )
        self._data_access = BatchJobDataAccess(self._config)
        self._data_service = BatchJobDataService(self._config, self._data_access)
        self._s3_service = S3TransferService()
        self._sftp_service = SftpTransferService()

    async def run(self) -> dict:
        """Execute the batch workflow end-to-end.

        Returns:
            Summary dictionary containing counts and destinations.
        """

        rows, image_ids = await self._data_service.collect_rows()
        if not rows:
            return {"status": "no_data"}

        csv_path = self._write_csv(rows)
        destinations: List[str] = []

        try:
            if self._config.s3_access:
                destinations.append(self._s3_service.upload_file(csv_path))
            else:
                self._sftp_service.upload_files([csv_path])
                destinations.append("sftp")

            await self._data_access.update_output_filenames(csv_path.name, image_ids)
        finally:
            if csv_path.exists():
                csv_path.unlink(missing_ok=True)

        return {
            "status": "completed",
            "rows_exported": len(rows),
            "destinations": destinations,
            "filename": csv_path.name,
        }

    def _write_csv(self, rows: Sequence[OutputFileRow]) -> Path:
        """Persist output rows to the local staging directory.

        Args:
            rows: Ordered collection of output rows for CSV serialization.

        Returns:
            Path to the generated CSV file.
        """

        filename = f"{self._config.download_csv_file_name}_{datetime.utcnow():%d%m%Y%H%M%S}.csv"
        path = Path(self._config.local_directory).joinpath(filename)
        write_output_csv(path, rows)
        logger.log_agnostic(
            level="INFO",
            message="Generated batch CSV file",
            extra_fields={"path": str(path)},
        )
        return path
