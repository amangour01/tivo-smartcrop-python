"""File transfer services for the SmartCrop batch job."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Iterable

import paramiko

from src.cloud_services.aws.aws_wrapper import AWSBotoWrapper
from src.core.log import logger
from src.settings.config import app_settings


class S3TransferService:
    """Uploads generated CSV files to S3."""

    def __init__(self) -> None:
        """Initialise the transfer service with credentials from configuration."""

        self._aws_wrapper = AWSBotoWrapper()
        self._bucket, self._prefix = self._resolve_bucket_and_prefix()

    def upload_file(self, filepath: Path) -> str:
        """Upload a CSV file to S3 and return the object key.

        Args:
            filepath: Local path to the generated CSV file.

        Returns:
            Key of the uploaded object within the bucket.
        """

        key = f"{self._prefix}{filepath.name}" if self._prefix else filepath.name
        self._aws_wrapper.s3_client.upload_file(str(filepath), self._bucket, key)
        logger.log_agnostic(
            level="INFO",
            message="Uploaded batch file to S3",
            extra_fields={"bucket": self._bucket, "key": key},
        )
        return key

    @staticmethod
    def _resolve_bucket_and_prefix() -> tuple[str, str]:
        """Extract the SmartCrop bucket path from application settings."""

        service_accounts = app_settings.get("aws_config", {}).get("service_accounts", [])
        bucket_path = ""
        for account in service_accounts:
            uat_cfg = account.get("uat", {})
            if "smartcrop_bucket" in uat_cfg:
                bucket_path = uat_cfg["smartcrop_bucket"]
                break

        if not bucket_path:
            raise ValueError("smartcrop_bucket not configured under aws_config.service_accounts.uat")

        bucket_path = bucket_path.rstrip("/")
        if bucket_path.startswith("s3://"):
            bucket_path = bucket_path[len("s3://") :]

        parts = bucket_path.split("/", 1)
        bucket = parts[0]
        prefix = parts[1] if len(parts) > 1 else ""
        if prefix and not prefix.endswith("/"):
            prefix = f"{prefix}/"
        return bucket, prefix


class SftpTransferService:
    """Uploads batch job artifacts to SFTP."""

    def __init__(self) -> None:
        """Initialise SFTP credentials from configuration."""

        cfg = app_settings["smartcrop_ftp_config"]
        ports = cfg.get("ports", {})
        creds = cfg.get("credentials", {})
        directories = cfg.get("directories", {})
        self._host = cfg["host"]
        self._port = int(ports.get("output", cfg.get("port", 22)))
        self._audit_port = int(ports.get("audit", self._port))
        self._username = base64.b64decode(creds.get("username_b64", "")).decode()
        self._password = base64.b64decode(creds.get("password_b64", "")).decode()
        self._remote_dir = directories.get("output", "/")
        self._audit_dir = directories.get("audit", self._remote_dir)

    def upload_files(self, paths: Iterable[Path], audit: bool = False) -> None:
        """Upload each file to the configured SFTP directory.

        Args:
            paths: Iterable of file paths to upload.
            audit: When True, use the audit directory instead of the default directory.
        """

        remote_dir = self._audit_dir if audit else self._remote_dir
        port = self._audit_port if audit else self._port
        client = paramiko.SSHClient()
        client.load_system_host_keys()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        try:
            client.connect(
                hostname=self._host,
                port=port,
                username=self._username,
                password=self._password,
                timeout=30,
            )
            logger.log_agnostic(
                level="INFO",
                message="Connected to SFTP server",
                extra_fields={"host": self._host, "remote_dir": remote_dir},
            )
            with client.open_sftp() as sftp:
                sftp.chdir(remote_dir)
                for path in paths:
                    sftp.put(str(path), path.name)
                    logger.log_agnostic(
                        level="INFO",
                        message="Uploaded file to SFTP",
                        extra_fields={"file": path.name},
                    )
        finally:
            client.close()
