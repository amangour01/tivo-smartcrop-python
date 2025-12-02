"""File transfer services for the SmartCrop batch job."""

from __future__ import annotations

import base64
import socket
import time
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
        try:
            self._aws_wrapper.s3_client.upload_file(str(filepath), self._bucket, key)
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic(
                level="ERROR",
                message=(
                    "Failed to upload batch file to S3 | "
                    f"bucket={self._bucket}, key={key}, error={exc}"
                ),
            )
            raise
        else:
            logger.log_agnostic(
                level="INFO",
                message=(
                    "Uploaded batch file to S3 | "
                    f"bucket={self._bucket}, key={key}"
                ),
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
        self._connect_timeout = float(cfg.get("connect_timeout_seconds") or 30)
        self._banner_timeout = float(cfg.get("banner_timeout_seconds") or 60)
        self._auth_timeout = float(cfg.get("auth_timeout_seconds") or 30)
        self._max_connect_attempts = int(cfg.get("connect_retries") or 3)
        self._retry_delay = float(cfg.get("connect_retry_delay_seconds") or 5)

    def upload_files(self, paths: Iterable[Path], audit: bool = False) -> None:
        """Upload each file to the configured SFTP directory.

        Args:
            paths: Iterable of file paths to upload.
            audit: When True, use the audit directory instead of the default directory.
        """

        remote_dir = self._audit_dir if audit else self._remote_dir
        port = self._audit_port if audit else self._port
        try:
            with paramiko.Transport((self._host, port)) as transport:
                transport.connect(username=self._username, password=self._password)
                logger.log_agnostic(
                    level="INFO",
                    message=(
                        "Connected to SFTP | "
                        f"host={self._host}, port={port}, remote_dir={remote_dir}"
                    ),
                )
                sftp = paramiko.SFTPClient.from_transport(transport)
                sftp.chdir(remote_dir)
                for path in paths:
                    sftp.put(str(path), path.name)
                    logger.log_agnostic(
                        level="INFO",
                        message=f"Uploaded file to SFTP | file={path.name}",
                    )
        except Exception as exc:  # noqa: BLE001
            logger.log_agnostic(
                level="ERROR",
                message=(
                    "Failed to upload files to SFTP | "
                    f"host={self._host}, remote_dir={remote_dir}, error={exc}"
                ),
            )
            raise
        finally:
            if transport:
                transport.close()

    def _open_transport(self, port: int) -> paramiko.Transport:
        """Create and authenticate an SFTP transport with retry and backoff."""

        attempts = 0
        last_exc: Exception | None = None
        max_attempts = max(self._max_connect_attempts, 1)
        while attempts < max_attempts:
            attempts += 1
            transport: paramiko.Transport | None = None
            sock: socket.socket | None = None
            try:
                sock = socket.create_connection((self._host, port), timeout=self._connect_timeout)
                sock.settimeout(self._connect_timeout)
                transport = paramiko.Transport(sock)
                transport.banner_timeout = self._banner_timeout
                transport.auth_timeout = self._auth_timeout
                transport.set_keepalive(30)
                transport.connect(
                    username=self._username,
                    password=self._password,
                    hostkey=None,
                )
                return transport
            except (paramiko.ssh_exception.SSHException, socket.timeout, OSError) as exc:
                last_exc = exc
                if transport is not None:
                    transport.close()
                elif sock is not None:
                    sock.close()
                logger.log_agnostic(
                    level="WARNING",
                    message=(
                        "SFTP connection attempt failed | "
                        f"host={self._host}, port={port}, attempt={attempts}, "
                        f"max_attempts={max_attempts}, error={exc}"
                    ),
                )
                if attempts >= max_attempts:
                    break
                time.sleep(self._retry_delay)
            except Exception as exc:  # Unexpected failures
                last_exc = exc
                if transport is not None:
                    transport.close()
                elif sock is not None:
                    sock.close()
                logger.log_agnostic(
                    level="WARNING",
                    message=(
                        "Unexpected SFTP connection failure | "
                        f"host={self._host}, port={port}, attempt={attempts}, "
                        f"max_attempts={max_attempts}, error={exc}"
                    ),
                )
                if attempts >= max_attempts:
                    break
                time.sleep(self._retry_delay)

        if last_exc:
            raise last_exc
        raise paramiko.ssh_exception.SSHException("Unable to establish SFTP connection; no attempts executed")
