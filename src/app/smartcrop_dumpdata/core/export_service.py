"""Service responsible for exporting SmartCrop data dumps."""

from __future__ import annotations

import base64
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Dict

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
        summary: Dict[str, object] = {
            "timestamp": timestamp,
            "request": {"date_range": date_range},
            "exports": [],
            "total_records": 0,
            "total_files": 0,
            "run_status": "pending",
        }
        logger.log_agnostic(
            "INFO",
            f"Starting dump data export run | date_range={date_range} timestamp={timestamp}",
        )

        try:
            # Build the export plan so that each dataset produces a timestamped filename.
            export_specs = [
                (
                    f"{self._config.program_filename}_{timestamp}.csv",
                    "SELECT * FROM vwProgramImage;",
                    "program",
                ),
                (
                    f"{self._config.aspect_filename}_{timestamp}.csv",
                    "SELECT * FROM vwAspectRatioImages;",
                    "aspect",
                ),
                (
                    f"{self._config.summary_filename}_{timestamp}.csv",
                    f"SELECT * FROM smartcrop_reports({date_range});",
                    "summary",
                ),
            ]

            data_exports: List[dict] = []
            for filename, query, label in export_specs:
                path, record_count = await self._export_query(filename, query)
                file_entry = {
                    "filename": path.name,
                    "local_path": str(path),
                    "category": label,
                    "records": record_count,
                    "uploaded": False,
                    "destination": None,
                }
                summary["exports"].append(file_entry)
                summary["total_records"] += record_count
                data_exports.append({"path": path, "entry": file_entry})
                logger.log_agnostic(
                    "INFO",
                    f"Prepared dump file | filename={path.name} records={record_count}",
                )

            upload_results = self._upload_files([item["path"] for item in data_exports], audit=False)
            for result in upload_results:
                for export in data_exports:
                    if export["path"].name == result["filename"]:
                        export["entry"]["uploaded"] = True
                        export["entry"]["destination"] = result["destination"]
                        break

            # Audit dataset is generated separately because it lands in a different directory.
            audit_path, audit_records = await self._export_query(
                f"{self._config.audit_filename}_{timestamp}.csv",
                f"SELECT * FROM programimage_audit_reports({date_range});",
            )
            audit_entry = {
                "filename": audit_path.name,
                "local_path": str(audit_path),
                "category": "audit",
                "records": audit_records,
                "uploaded": False,
                "destination": None,
            }
            summary["exports"].append(audit_entry)
            summary["total_records"] += audit_records

            audit_upload_results = self._upload_files([audit_path], audit=True)
            for result in audit_upload_results:
                if result["filename"] == audit_entry["filename"]:
                    audit_entry["uploaded"] = True
                    audit_entry["destination"] = result["destination"]
                    break

            summary["total_files"] = len(summary["exports"])
            summary["run_status"] = "completed"
            message = (
                "Dump data export completed successfully. "
                f"Files exported: {summary['total_files']}, total records: {summary['total_records']}."
            )
            logger.log_agnostic("INFO", message)
            return {"status": "success", "message": message, "data": summary}
        except Exception as exc:  # noqa: BLE001
            summary["run_status"] = "error"
            summary["error"] = str(exc)
            summary["total_files"] = len(summary["exports"])
            logger.log_agnostic("ERROR", f"Dump data export failed: {exc}")
            return {
                "status": "error",
                "message": f"Dump data export failed: {exc}",
                "data": summary,
            }

    async def _export_query(self, filename: str, query: str) -> tuple[Path, int]:
        """Execute a SQL query and write the result to CSV.

        Args:
            filename: Target file name (without directory).
            query: SQL text to execute.

        Returns:
            Full path to the generated CSV file and number of records exported.
        """

        try:
            df = await self._db.execute_query_async(query)
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic(
                "ERROR", f"Failed to execute dump query | filename={filename} error={exc}"
            )
            raise RuntimeError(f"Failed to execute export query for {filename}: {exc}") from exc

        if df is None:
            df = pd.DataFrame()
        record_count = len(df.index)

        target_dir = Path(self._config.local_path)
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / filename

        try:
            df.to_csv(path, index=False)
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"Failed to write dump file | path={path} error={exc}")
            raise RuntimeError(f"Failed to write dump file {path}: {exc}") from exc

        logger.log_agnostic(
            "INFO",
            f"Exported SmartCrop data dump | query='{query}' path={path} records={record_count}",
        )
        return path, record_count

    def _upload_files(self, files: Iterable[Path], audit: bool) -> List[dict]:
        """Upload files to the configured SFTP location.

        Args:
            files: Iterable of CSV file paths to upload.
            audit: When True, uses the audit destination; otherwise the primary directory.

        Returns:
            List of dictionaries describing the upload results.
        """

        files = list(files)
        username = base64.b64decode(self._config.ftp_username_b64).decode()
        password = base64.b64decode(self._config.ftp_password_b64).decode()
        remote_dir = self._config.ftp_audit_dir if audit else self._config.ftp_remote_dir
        port = self._config.ftp_audit_port if audit else self._config.ftp_port

        client = paramiko.SSHClient()
        client.load_system_host_keys()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        results: List[dict] = []
        directory_label = "audit" if audit else "output"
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
                        message=(
                            "Uploaded dump file to SFTP | "
                            f"file={file_path.name}, remote_dir={remote_dir}"
                        ),
                    )
                    file_path.unlink(missing_ok=True)
                    results.append(
                        {
                            "filename": file_path.name,
                            "destination": remote_dir,
                            "directory_type": directory_label,
                        }
                    )
            return results
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic(
                "ERROR",
                f"SFTP upload failed | directory_type={directory_label} error={exc}",
            )
            raise RuntimeError(
                f"Failed to upload dump files to the {directory_label} directory: {exc}"
            ) from exc
        finally:
            client.close()
