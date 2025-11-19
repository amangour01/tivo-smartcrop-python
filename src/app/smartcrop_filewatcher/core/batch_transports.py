"""Transport services for the SmartCrop batch export job."""

from __future__ import annotations

import base64
import os
from pathlib import Path

import boto3
import paramiko

from src.core.log import logger
from src.settings.config import app_settings

from .batch_job_config import BatchJobSettings


class BatchFTPService:
    """Upload generated CSV files to SFTP destinations."""

    def __init__(self, settings: BatchJobSettings | None = None) -> None:
        """Initialise the transport with configuration.

        Args:
            settings (BatchJobSettings | None): Optional preloaded configuration.
        """
        self.settings = settings or BatchJobSettings.load()
        ftp_cfg = app_settings.get("smartcrop_ftp_config", {})
        directories = ftp_cfg.get("directories", {})
        creds = ftp_cfg.get("credentials", {})
        output_port = ftp_cfg.get("ports", {}).get("output", ftp_cfg.get("port", 22))
        audit_port = ftp_cfg.get("ports", {}).get("audit", output_port)
        self.ftp_config = {
            "host": ftp_cfg.get("host"),
            "port": output_port,
            "audit_port": audit_port,
            "remote_dir": directories.get("output", "/"),
            "audit_dir": directories.get("audit", directories.get("output", "/")),
            "username_b64": creds.get("username_b64", ""),
            "password_b64": creds.get("password_b64", ""),
        }

    def upload(self, file_path: Path) -> bool:
        """Upload the specified file over SFTP.

        Args:
            file_path: Path to the local CSV.

        Returns:
            bool: True on successful upload.
        """
        if not self.ftp_config:
            logger.log_agnostic("WARNING", "FTP configuration is missing; skipping upload")
            return False

        host = self.ftp_config.get("host")
        port = int(self.ftp_config.get("port", 22))
        remote_dir = self.ftp_config.get("remote_dir", "/")
        username = self._decode(self.ftp_config.get("username_b64", ""))
        password = self._decode(self.ftp_config.get("password_b64", ""))

        if not host or not username or not password:
            logger.log_agnostic(
                "ERROR",
                "Incomplete FTP configuration; host or credentials missing",
            )
            return False

        logger.log_agnostic(
            "INFO",
            f"Uploading SmartCrop manifest to SFTP {host}:{port}{remote_dir}",
        )
        try:
            with paramiko.Transport((host, port)) as transport:
                transport.connect(username=username, password=password)
                with paramiko.SFTPClient.from_transport(transport) as client:
                    client.chdir(remote_dir)
                    client.put(str(file_path), os.path.join(remote_dir, file_path.name))
            logger.log_agnostic("INFO", "SFTP upload completed successfully")
            return True
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"SFTP upload failed: {exc}")
            return False

    @staticmethod
    def _decode(value: str) -> str:
        """Base64 decode helper that tolerates empty values.

        Args:
            value (str): Base64 encoded string.

        Returns:
            str: Decoded plaintext.
        """
        if not value:
            return ""
        return base64.b64decode(value).decode("utf-8")


class BatchS3Service:
    """Upload generated CSV files to Amazon S3."""

    def __init__(self, settings: BatchJobSettings | None = None) -> None:
        """Initialise the transport with configuration.

        Args:
            settings (BatchJobSettings | None): Optional preloaded configuration.
        """
        self.settings = settings or BatchJobSettings.load()
        self._client = None
        self._bucket, self._prefix = self._resolve_bucket_and_prefix()

    @property
    def client(self):
        """Create (or return) the boto3 S3 client.

        Returns:
            boto3.client: Lazily instantiated S3 client.
        """
        if self._client is None:
            self._client = boto3.client(
                "s3",
                aws_access_key_id=self.s3_config.get("access_key"),
                aws_secret_access_key=self.s3_config.get("secret_key"),
            )
        return self._client

    def upload(self, file_path: Path) -> bool:
        """Upload the specified file to S3.

        Args:
            file_path: Path to the local CSV file.

        Returns:
            bool: True on successful upload.
        """
        bucket = self._bucket
        if not bucket:
            logger.log_agnostic("WARNING", "S3 configuration missing bucket name; skipping upload")
            return False

        key = f"{self._prefix}{file_path.name}" if self._prefix else file_path.name
        logger.log_agnostic(
            "INFO",
            f"Uploading SmartCrop manifest to s3://{bucket}/{key}",
        )
        try:
            self.client.upload_file(str(file_path), bucket, key)
            logger.log_agnostic("INFO", "S3 upload completed successfully")
            return True
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"S3 upload failed: {exc}")
            return False

    @staticmethod
    def _resolve_bucket_and_prefix() -> tuple[str, str]:
        """Resolve SmartCrop bucket information from configuration."""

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

        bucket, prefix = (bucket_path.split("/", 1) + [""])[:2]
        if prefix and not prefix.endswith("/"):
            prefix = f"{prefix}/"
        return bucket, prefix
