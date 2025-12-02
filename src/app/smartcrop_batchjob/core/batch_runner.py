"""Orchestrator for the SmartCrop batch job."""

from __future__ import annotations

import os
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
        middleware_section = app_settings.get("processing_middleware", {})
        middleware_env = os.getenv("PROCESSING_MIDDLEWARE", "ec2_instance")
        middleware_cfg = middleware_section.get("middleware", {}).get(middleware_env, {})
        root_path = middleware_cfg.get("root_path", "")
        folder_name = middleware_cfg.get("folder_name", "processing_middleware")
        if root_path:
            local_dir = Path(root_path, folder_name, "smartcrop_batchjob")
        else:
            local_dir = Path(cfg["output_directory"])
        local_dir.mkdir(parents=True, exist_ok=True)

        self._config = BatchJobConfig(
            local_directory=str(local_dir),
            download_csv_file_name=cfg["download_csv_file_name"],
            rows_restriction=int(cfg["rows_restriction"]),
            s3_access=cfg["s3_access"].upper() == "Y",
            is_proxy=cfg["is_proxy"].upper() == "Y",
            origin_base_url=cdn_cfg.get("origin_base_url", ""),
            rewrite_base_url=cdn_cfg.get("rewrite_base_url", ""),
        )
        self._data_access = BatchJobDataAccess(self._config)
        self._data_service = BatchJobDataService(self._config, self._data_access)
        self._s3_service = S3TransferService()
        self._sftp_service = SftpTransferService()

    async def run(self) -> dict:
        """Execute the batch workflow end-to-end.
            Collect Operator approved images, If QA is active mark QA rejected if no recors found generate CSV, and transfer to destination(s).

        Returns:
            Summary dictionary containing counts and destinations.
        """

        logger.log_agnostic(level="INFO", message="Starting SmartCrop batch job run")
        rows, image_ids = await self._data_service.collect_rows()
        if not rows:
            logger.log_agnostic(
                level="INFO",
                message="SmartCrop batch job run completed with no available data",
            )
            return {"status": "no_data"}

        csv_path = self._write_csv(rows)
        destinations: List[str] = []

        try:
            # if self._config.s3_access:
            #     destinations.append(self._s3_service.upload_file(csv_path))
            # else:
            self._sftp_service.upload_files([csv_path])
            destinations.append("sftp")

            await self._data_access.update_output_filenames(csv_path.name, image_ids)
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic(
                level="ERROR",
                message=f"SmartCrop batch job run failed | error={exc}",
            )
            raise
        finally:
            if csv_path.exists():
                csv_path.unlink(missing_ok=True)

        summary = {
            "status": "completed",
            "rows_exported": len(rows),
            "destinations": destinations,
            "filename": csv_path.name,
        }
        logger.log_agnostic(
            level="INFO",
            message=(
                "SmartCrop batch job run completed successfully | "
                f"rows_exported={len(rows)}, destinations={destinations}"
            ),
        )
        return summary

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
            message=f"Generated batch CSV file | path={path}",
        )
        return path
