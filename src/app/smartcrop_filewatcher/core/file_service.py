"""File orchestration service translating .NET FileService.

Decides source (S3/SFTP), downloads files into a local processing folder,
selects provider parser based on filename prefixes/groups, and persists data.
"""

from __future__ import annotations

import os
from typing import Dict, List, Tuple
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
            if lower.startswith(p.lower()):
                return p, SlingProvider()
        for p in self.group_c:
            if lower.startswith(p.lower()):
                return p, EmailProvider()
        return "", None

    async def run_local_folder(self, folder_path: str) -> bool:
        """Process all Excel files in a local folder path.

        Args:
            folder_path: Local path containing downloaded Excel files
        """
        try:
            if not os.path.isdir(folder_path):
                logger.log_agnostic(
                    "WARNING",
                    f"Please make sure the InputFolder [{folder_path}] exists, then restart the service.",
                )
                return False

            file_names = [f for f in os.listdir(folder_path) if f.lower().endswith((".xlsx", ".xls"))]
            for file_name in file_names:
                full_path = os.path.join(folder_path, file_name)
                prov_name, reader = self._detect_provider(file_name)
                if not reader:
                    logger.log_agnostic("INFO", f"No provider matched for file: {file_name}")
                    continue

                records = reader.read_excel(full_path, file_name, prov_name)
                if records:
                    ok, _ = self.data_service.save_data(records)
                    if ok:
                        logger.log_agnostic(
                            "INFO", f"Successfully inserted rows for file: {file_name}"
                        )
                    else:
                        logger.log_agnostic(
                            "ERROR", f"Failed to persist rows for file: {file_name}"
                        )
                else:
                    logger.log_agnostic(
                        "INFO", f"{prov_name} file has empty or invalid value"
                    )
            return True
        except Exception as e:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"Input data exception: {e}")
            return False
