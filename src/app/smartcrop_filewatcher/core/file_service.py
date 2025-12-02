"""File orchestration service translating .NET FileService.

Decides source (S3/SFTP), downloads files into a local processing folder,
selects provider parser based on filename prefixes/groups, and persists data.
"""

from __future__ import annotations

import os
from typing import List, Tuple
from src.core.log import logger
from src.settings.config import app_settings
from src.cloud_services.aws.storage_utils import handle_s3_file
from src.common.common import check_if_file_exists
from .providers import (
    PressSiteProvider,
    TMDBProvider,
    SlingProvider,
    EmailProvider,
)
from .data_service import DataService


class FileService:
    """Main orchestrator for ingestion runs."""

    def __init__(self) -> None:
        self.data_service = DataService()

        # Provider groups sourced from configuration (with sane fallbacks)
        self.group_a = app_settings["smartcrop_filewatcher_settings"]["provider_file_type"].get("group_a", ["PressSite"])
        self.group_b = app_settings["smartcrop_filewatcher_settings"]["provider_file_type"].get("group_b", ["Sling"])
        self.group_c = app_settings["smartcrop_filewatcher_settings"]["provider_file_type"].get("group_c", ["Email"])

        # Download location configured in config.yml processing_middleware
        # Get middleware config based on environment
        middleware_config = app_settings["processing_middleware"]["middleware"][
            os.getenv("PROCESSING_MIDDLEWARE", "ec2_instance")
        ]

        # Get root path and folder name from config
        root_path = middleware_config["root_path"]
        folder_name = middleware_config["folder_name"]
        app_name = "smartcrop_filewatcher"
        self.download_dir = os.path.join(root_path, folder_name, app_name)

    def _detect_provider(self, file_name: str) -> Tuple[str, object]:
        """Detect provider by filename prefix and return instance of reader.

        Args:
            file_name: Incoming file name

        Returns:
            (provider_name, reader_instance)
        """
        lower = file_name.lower()
        for p in self.group_a:
            alias = "press" if p.lower() == "presssite" else p
            if lower.startswith(alias.lower()):
                if alias.lower() == "press":
                    p = "PressSite"
                return p, PressSiteProvider() if p.lower() in ("presssite", "tmdb", "gvidi") else PressSiteProvider()
        for p in self.group_b:
            p = p.lower()
            if lower.startswith(p):
                return p, SlingProvider()
        for p in self.group_c:
            if lower.startswith(p.lower()):
                return p, EmailProvider()
        return "", None

    async def run_local_folder(self, folder_path: str) -> dict:
        """Process all Excel files in a local folder path and return activity counts.

        Args:
            folder_path: Local path containing downloaded Excel files.

        Returns:
            dict: Summary including file-level record counts and total records persisted.
        """
        summary = {
            "folder_path": folder_path,
            "total_files": 0,
            "processed_files": [],
            "total_records": 0,
            "run_status": "pending",
        }
        try:
            if not os.path.isdir(folder_path):
                message = (
                    f"Input folder [{folder_path}] does not exist. "
                    "Please make sure the path is correct and accessible."
                )
                summary["run_status"] = "missing_folder"
                summary["error"] = message
                logger.log_agnostic("WARNING", message)
                return {"status": "error", "message": message, "data": summary}

            file_names = [f for f in os.listdir(folder_path) if f.lower().endswith((".xlsx", ".xls"))]
            summary["total_files"] = len(file_names)

            if not file_names:
                summary["run_status"] = "no_files"
                return {
                    "status": "success",
                    "message": "No Excel files found to process.",
                    "data": summary,
                }

            for file_name in file_names:
                full_path = os.path.join(folder_path, file_name)
                prov_name, reader = self._detect_provider(file_name)
                file_summary = {
                    "file_name": file_name,
                    "provider": prov_name,
                    "records_detected": 0,
                    "records_saved": 0,
                    "status": "pending",
                }

                if not reader:
                    file_summary["status"] = "no_provider"
                    file_summary["detail"] = "No matching provider found for filename pattern."
                    logger.log_agnostic("INFO", f"No provider matched for file: {file_name}")
                    summary["processed_files"].append(file_summary)
                    continue

                records = reader.read_excel(full_path, file_name, prov_name)
                record_count = len(records) if records else 0
                file_summary["records_detected"] = record_count

                if not records:
                    file_summary["status"] = "no_records"
                    file_summary["detail"] = "File contained no readable records."
                    logger.log_agnostic("INFO", f"{prov_name} file has empty or invalid value")
                    summary["processed_files"].append(file_summary)
                    continue

                ok, details = self.data_service.save_data(records)
                if ok:
                    file_summary["status"] = "processed"
                    file_summary["records_saved"] = record_count
                    logger.log_agnostic("INFO", f"Successfully inserted rows for file: {file_name}")
                else:
                    detail_msg = details.get("message") if isinstance(details, dict) else str(details)
                    file_summary["status"] = "save_failed"
                    file_summary["detail"] = detail_msg or "Failed to persist rows."
                    logger.log_agnostic("ERROR", f"Failed to persist rows for file: {file_name}: {detail_msg}")

                summary["processed_files"].append(file_summary)

            summary["total_records"] = sum(item["records_saved"] for item in summary["processed_files"])

            failure_statuses = {"save_failed", "no_provider"}
            if any(item["status"] in failure_statuses for item in summary["processed_files"]):
                summary["run_status"] = "partial_failure"
                message = "Processed files with one or more failures. Review data for details."
                return {"status": "error", "message": message, "data": summary}

            if summary["total_records"]:
                summary["run_status"] = "processed"
                message = (
                    f"Processed {len(summary['processed_files'])} file(s) with "
                    f"{summary['total_records']} record(s) saved."
                )
            else:
                summary["run_status"] = "no_records_saved"
                message = "Processed files but no records were saved."

            return {"status": "success", "message": message, "data": summary}
        except Exception as exc:  # noqa: BLE001
            summary["run_status"] = "error"
            summary["error"] = str(exc)
            logger.log_agnostic("ERROR", f"Input data exception: {exc}")
            return {
                "status": "error",
                "message": f"Failed to process local folder: {exc}",
                "data": summary,
            }
