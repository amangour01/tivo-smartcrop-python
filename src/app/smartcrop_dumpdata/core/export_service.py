"""Service responsible for exporting SmartCrop data dumps."""

from __future__ import annotations

import base64
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Tuple

import paramiko
import pandas as pd

from src.app.smartcrop_dumpdata.common.models import DumpDataConfig
from src.core.log import logger
from src.db.postgresql.postgresql import postgresql_obj__xperi_db as pg
from src.settings.config import app_settings


class DumpDataService:
    """Coordinates CSV extraction and SFTP uploads for data dumps."""

    def __init__(self) -> None:
        """Initialise the service with configuration and database handle."""

        cfg = app_settings["smartcrop_dumpdata"]
        ftp_cfg = app_settings["smartcrop_ftp_config"]
        ports = ftp_cfg.get("ports", {})
        directories = ftp_cfg.get("directories", {})
        creds = ftp_cfg.get("credentials", {})

        self._config = DumpDataConfig(
            local_path=cfg["local_path"],
            program_filename=cfg["filenames"]["program"],
            aspect_filename=cfg["filenames"]["aspect"],
            summary_filename=cfg["filenames"]["summary"],
            audit_filename=cfg["filenames"]["audit"],
            ftp_host=ftp_cfg["host"],
            ftp_port=int(ports.get("output", ftp_cfg.get("port", 22))),
            ftp_remote_dir=directories.get("output", "/"),
            ftp_audit_dir=directories.get("audit", directories.get("output", "/")),
            ftp_audit_port=int(ports.get("audit", ports.get("output", ftp_cfg.get("port", 22)))),
            ftp_username_b64=creds.get("username_b64", ""),
            ftp_password_b64=creds.get("password_b64", ""),
        )
        self._db = pg

    async def run(self, date_range: int) -> dict:
        """Execute the export workflow.

        Args:
            date_range: Number of days to include in the report functions.

        Returns:
            Summary of the generated files and upload destinations.
        """

        timestamp = datetime.utcnow().strftime("%d%m%Y%H%M%S")
        generated_files: List[Path] = []

        export_specs = [
            (
                f"{self._config.program_filename}_{timestamp}.csv",
                "SELECT * FROM vwProgramImage;",
                False,
            ),
            (
                f"{self._config.aspect_filename}_{timestamp}.csv",
                "SELECT * FROM vwAspectRatioImages;",
                False,
            ),
            (
                f"{self._config.summary_filename}_{timestamp}.csv",
                f"SELECT * FROM smartcrop_reports({date_range});",
                False,
            ),
        ]

        for filename, query, _ in export_specs:
            path = await self._export_query(filename, query)
            generated_files.append(path)

        self._upload_files(generated_files, audit=False)

        audit_file = await self._export_query(
            f"{self._config.audit_filename}_{timestamp}.csv",
            f"SELECT * FROM programimage_audit_reports({date_range});",
        )
        self._upload_files([audit_file], audit=True)

        return {
            "status": "completed",
            "files_uploaded": [path.name for path in generated_files] + [audit_file.name],
        }

    async def _export_query(self, filename: str, query: str) -> Path:
        """Execute a SQL query and write the result to CSV.

        Args:
            filename: Target file name (without directory).
            query: SQL text to execute.

        Returns:
            Full path to the generated CSV file.
        """

        df = await self._db.execute_query_async(query)
        if df is None:
            df = pd.DataFrame()

        target_dir = Path(self._config.local_path)
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / filename
        df.to_csv(path, index=False)
        logger.log_agnostic(
            level="INFO",
            message="Exported SmartCrop data dump",
            extra_fields={"query": query, "path": str(path)},
        )
        return path

    def _upload_files(self, files: Iterable[Path], audit: bool) -> None:
        """Upload files to the configured SFTP location.

        Args:
            files: Iterable of CSV file paths to upload.
            audit: When True, uses the audit destination; otherwise the primary directory.
        """

        username = base64.b64decode(self._config.ftp_username_b64).decode()
        password = base64.b64decode(self._config.ftp_password_b64).decode()
        remote_dir = self._config.ftp_audit_dir if audit else self._config.ftp_remote_dir
        port = self._config.ftp_audit_port if audit else self._config.ftp_port

        client = paramiko.SSHClient()
        client.load_system_host_keys()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            client.connect(
                hostname=self._config.ftp_host,
                port=port,
                username=username,
                password=password,
                timeout=30,
            )
            with client.open_sftp() as sftp:
                sftp.chdir(remote_dir)
                for file_path in files:
                    sftp.put(str(file_path), file_path.name)
                    logger.log_agnostic(
                        level="INFO",
                        message="Uploaded dump file to SFTP",
                        extra_fields={"file": file_path.name, "remote_dir": remote_dir},
                    )
                    file_path.unlink(missing_ok=True)
        finally:
            client.close()
