"""Configuration helpers for the SmartCrop batch export job."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict

from src.common.exceptions import ConfigurationError
from src.core.log import logger
from src.settings.config import app_settings


def _resolve_output_directory(config: Dict[str, Any]) -> Path:
    """Calculate the directory used to stage generated CSV files.

    Args:
        config (Dict[str, Any]): Raw configuration dictionary loaded from app settings.

    Returns:
        Path: Absolute path to the staging directory.
    """
    override = (config.get("output_directory") or "").strip()
    if override:
        return Path(override).expanduser().resolve()

    middleware_section = app_settings.get("processing_middleware", {})
    middleware_key = os.getenv("PROCESSING_MIDDLEWARE", "ec2_instance")
    middleware_cfg = middleware_section.get("middleware", {}).get(middleware_key, {})
    root_path = middleware_cfg.get("root_path") or os.getcwd()
    folder_name = middleware_cfg.get("folder_name", "processing_middleware")
    staging_dir = Path(root_path, folder_name, "smartcrop_filewatcher", "batch_output")
    return staging_dir.resolve()


@dataclass(frozen=True)
class BatchJobSettings:
    """Strongly typed configuration for the SmartCrop batch job."""

    s3_access: bool
    is_proxy: bool
    download_csv_file_name: str
    output_directory: Path
    rows_restriction: int
    view_name: str
    programimage_table: str
    aspectratio_table: str
    imagetype_table: str
    role_table: str
    origin_base_url: str
    rewrite_base_url: str

    @classmethod
    def load(cls) -> "BatchJobSettings":
        """Build settings from the shared application configuration.

        Returns:
            BatchJobSettings: Fully hydrated configuration object.

        Raises:
            ConfigurationError: Raised when required configuration is missing.
        """
        config = app_settings.get("smartcrop_filewatcher_batchjob")
        if not config:
            raise ConfigurationError("Missing smartcrop batch job configuration")

        output_dir = _resolve_output_directory(config)
        output_dir.mkdir(parents=True, exist_ok=True)

        cdn_cfg = app_settings.get("smartcrop_service", {}).get("cdn", {})

        settings = cls(
            s3_access=str(config.get("s3_access", "N")).upper() == "Y",
            is_proxy=str(config.get("is_proxy", "N")).upper() == "Y",
            download_csv_file_name=config.get("download_csv_file_name", "TivoBatchFile"),
            output_directory=output_dir,
            rows_restriction=int(config.get("rows_restriction", 500)),
            view_name=config.get("view_name", "vwoutputfile"),
            programimage_table=config.get("programimage_table", "programimage"),
            aspectratio_table=config.get("aspectratio_table", "aspectratioimages"),
            imagetype_table=config.get("imagetype_table", "imagetypelookup"),
            role_table=config.get("role_table", "role"),
            origin_base_url=cdn_cfg.get("origin_base_url", ""),
            rewrite_base_url=cdn_cfg.get("rewrite_base_url", ""),
        )
        logger.log_agnostic(
            level="INFO",
            message="SmartCrop batch job settings loaded",
            extra_fields={
                "output_directory": str(settings.output_directory),
                "rows_restriction": settings.rows_restriction,
                "s3_access": settings.s3_access,
            },
        )
        return settings
