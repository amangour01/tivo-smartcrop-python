"""Downloaders for S3 and SFTP sources for SmartCrop Filewatcher."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import List, Optional
import base64
import boto3
import paramiko

from src.core.log import logger
from src.settings.config import app_settings
from src.db.postgresql.postgresql import postgresql_obj__xperi_db as pg


def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _normalize_datecreated(dt: datetime) -> datetime:
    """Normalize timestamps for smartcrop_uploadfiles.datecreated comparisons."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.replace(second=0, microsecond=0)


def _insert_smartcrop_uploadfiles_if_new(filename: str, file_dt: datetime) -> bool:
    """Insert into smartcrop_uploadfiles if not present for same name+datecreated.

    Returns True if a new record was inserted (i.e. file should be downloaded).
    """
    try:
        datecreated = _normalize_datecreated(file_dt)
        logger.log_agnostic(
            "INFO",
            f"Checking smartcrop_uploadfiles for filename={filename} datecreated={datecreated.isoformat()}",
        )
        exists = pg.check_entry_exists(
            table_name="smartcrop_uploadfiles", column_name="filename", value=filename
        )
        if exists:
            # Further verify by datecreated match
            q = (
                "SELECT 1 FROM smartcrop_uploadfiles "
                "WHERE filename=:fn AND datecreated=:ca LIMIT 1"
            )
            res = pg.execute_query(q, {"fn": filename, "ca": datecreated})
            if res is not None and not res.empty:
                logger.log_agnostic(
                    "INFO",
                    f"Duplicate file detected (name+datecreated): {filename} {datecreated.isoformat()}",
                )
                return False
            logger.log_agnostic(
                "INFO",
                f"Filename {filename} exists with different datecreated; inserting new record",
            )

        # Insert new record
        insert_q = (
            "INSERT INTO smartcrop_uploadfiles "
            "(filename, status, createdby, modifiedby, dateuploaded, datemodified, datecreated) "
            "VALUES (:fn, 0, 1, 1, now(), now(), :ca)"
        )
        pg.execute_query(insert_q, {"fn": filename, "ca": datecreated})
        logger.log_agnostic("INFO", f"Recorded file in smartcrop_uploadfiles: {filename}")
        return True
    except Exception as e:  # noqa: BLE001
        logger.log_agnostic("ERROR", f"Failed to add smartcrop_uploadfiles entry: {e}")
        return False


class S3Downloader:
    """List and download Excel files from configured S3 prefixes."""

    def __init__(self, local_dir: Optional[str] = None) -> None:
        self.local_dir = local_dir or app_settings["processing_middleware"]["local_filesystem"][
            "root_path"
        ]
        self.s3 = boto3.client("s3")
        self.sources: List[dict] = app_settings.get("filewatcher", {}).get("s3_sources", [])
        logger.log_agnostic(
            "INFO",
            f"S3Downloader initialized with target dir {self.local_dir} and {len(self.sources)} sources",
        )

    def download(self) -> dict:
        """Download eligible files and provide a summary payload."""
        summary = {
            "total_sources": len(self.sources),
            "total_files": 0,
            "new_files": 0,
            "existing_files": 0,
            "new_filenames": [],
            "run_status": "pending",
        }
        try:
            _ensure_dir(self.local_dir)
            logger.log_agnostic(
                "INFO",
                f"Starting S3 download cycle into {self.local_dir} for {len(self.sources)} sources",
            )
            if not self.sources:
                summary["run_status"] = "no_sources"
                logger.log_agnostic("INFO", "S3 download skipped; no sources configured")
                return {
                    "status": "success",
                    "message": "No S3 sources configured for download.",
                    "data": summary,
                }

            for src in self.sources:
                bucket = src.get("bucket")
                prefix = src.get("prefix", "")
                logger.log_agnostic(
                    "INFO",
                    f"Listing S3 objects for bucket={bucket} prefix={prefix}",
                )
                paginator = self.s3.get_paginator("list_objects_v2")
                for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
                    for obj in page.get("Contents", []):
                        key = obj["Key"]
                        if not (key.lower().endswith(".xlsx") or key.lower().endswith(".xls")):
                            logger.log_agnostic(
                                "INFO",
                                f"Skipping non-Excel object {key} in bucket {bucket}",
                            )
                            continue
                        summary["total_files"] += 1
                        filename = os.path.basename(key)
                        last_modified = obj["LastModified"]
                        if not _insert_smartcrop_uploadfiles_if_new(filename, last_modified):
                            summary["existing_files"] += 1
                            logger.log_agnostic(
                                "INFO",
                                f"Skipping download for {filename}; already handled",
                            )
                            continue
                        dest_path = os.path.join(self.local_dir, filename)
                        _ensure_dir(os.path.dirname(dest_path))
                        self.s3.download_file(Bucket=bucket, Key=key, Filename=dest_path)
                        logger.log_agnostic(
                            "INFO", f"Downloaded from S3: s3://{bucket}/{key} -> {dest_path}"
                        )
                        summary["new_files"] += 1
                        summary["new_filenames"].append(filename)

            if summary["new_files"]:
                summary["run_status"] = "new_files_downloaded"
                message = f"Downloaded {summary['new_files']} new S3 file(s)."
            else:
                summary["run_status"] = "no_new_files"
                message = "No new S3 files to download."

            logger.log_agnostic(
                "INFO",
                "S3 download cycle complete; files downloaded"
                if summary["new_files"]
                else "S3 download cycle complete; no new files",
            )
            return {"status": "success", "message": message, "data": summary}
        except Exception as exc:  # noqa: BLE001
            summary["run_status"] = "error"
            summary["error"] = str(exc)
            logger.log_agnostic("ERROR", f"S3 download error: {exc}")
            return {
                "status": "error",
                "message": f"S3 download failed: {exc}",
                "data": summary,
            }


class SFTPDownloader:
    """Download Excel files over SFTP (with optional HTTP proxy)."""

    def __init__(self, local_dir: Optional[str] = None) -> None:
        # Get middleware config based on environment
        middleware_config = app_settings["processing_middleware"]["middleware"][
            os.getenv("PROCESSING_MIDDLEWARE", "ec2_instance")
        ]

        # Get root path and folder name from config
        root_path = middleware_config["root_path"]
        folder_name = middleware_config["folder_name"]
        app_name = "smartcrop_filewatcher"
        self.local_dir = os.path.join(root_path, folder_name, app_name)
        ftp_cfg = app_settings.get("smartcrop_ftp_config", {})
        credentials = ftp_cfg.get("credentials", {})
        directories = ftp_cfg.get("directories", {})
        proxy_cfg = ftp_cfg.get("proxy", {})

        input_dir = directories.get("input")
        self.sources: List[dict] = []
        if ftp_cfg and input_dir:
            self.sources.append(
                {
                    "host": ftp_cfg.get("host"),
                    "port": ftp_cfg.get("ports", {}).get("input", ftp_cfg.get("port", 22)),
                    "remote_dir": input_dir,
                    "username_b64": credentials.get("username_b64", ""),
                    "password_b64": credentials.get("password_b64", ""),
                    "proxy": proxy_cfg,
                }
            )

        logger.log_agnostic(
            "INFO",
            f"SFTPDownloader initialized with target dir {self.local_dir} and {len(self.sources)} sources",
        )

    def download(self) -> dict:
        """Download eligible files and provide a summary payload."""
        summary = {
            "total_sources": len(self.sources),
            "total_files": 0,
            "new_files": 0,
            "existing_files": 0,
            "new_filenames": [],
            "run_status": "pending",
        }
        try:
            _ensure_dir(self.local_dir)
            logger.log_agnostic(
                "INFO",
                f"Starting SFTP download cycle into {self.local_dir} for {len(self.sources)} sources",
            )
            if not self.sources:
                summary["run_status"] = "no_sources"
                logger.log_agnostic("INFO", "SFTP download skipped; no sources configured")
                return {
                    "status": "success",
                    "message": "No SFTP sources configured for download.",
                    "data": summary,
                }

            for src in self.sources:
                host = src.get("host")
                port = int(src.get("port", 22))
                remote_dir = src.get("remote_dir")
                username = base64.b64decode(src.get("username_b64")).decode("utf-8")
                password = base64.b64decode(src.get("password_b64")).decode("utf-8")
                logger.log_agnostic(
                    "INFO",
                    f"Connecting to SFTP host={host} port={port} remote_dir={remote_dir}",
                )

                proxy = src.get("proxy", {})
                proxy_host = proxy.get("host")
                proxy_port = int(proxy.get("port", 0))
                proxy_user = proxy.get("username", "")
                proxy_pass = proxy.get("password", "")

                if proxy_host and proxy_port:
                    transport = paramiko.Transport((host, port))
                    # Paramiko doesn't implement HTTP proxy natively for SFTP; in practice
                    # a SOCKS proxy would be used. For parity, attempt direct connect if proxy unsupported.
                    logger.log_agnostic(
                        "WARNING",
                        "Proxy configuration detected for SFTP, but direct transport will be attempted",
                    )

                with paramiko.Transport((host, port)) as transport:
                    transport.connect(username=username, password=password)
                    sftp = paramiko.SFTPClient.from_transport(transport)
                    try:
                        logger.log_agnostic(
                            "INFO",
                            f"Listing entries in SFTP directory {remote_dir}",
                        )
                        for entry in sftp.listdir_attr(remote_dir):
                            name = entry.filename
                            if not (name.lower().endswith(".xlsx") or name.lower().endswith(".xls")):
                                logger.log_agnostic(
                                    "INFO",
                                    f"Skipping non-Excel file {name} in SFTP directory {remote_dir}",
                                )
                                continue
                            summary["total_files"] += 1
                            last_write = datetime.fromtimestamp(entry.st_mtime, timezone.utc)
                            if not _insert_smartcrop_uploadfiles_if_new(name, last_write):
                                summary["existing_files"] += 1
                                logger.log_agnostic(
                                    "INFO",
                                    f"Skipping download for {name}; already handled",
                                )
                                continue
                            remote_path = os.path.join(remote_dir, name)
                            local_path = os.path.join(self.local_dir, name)
                            _ensure_dir(os.path.dirname(local_path))
                            with open(local_path, "wb") as f_out:
                                sftp.getfo(remote_path, f_out)
                            logger.log_agnostic(
                                "INFO", f"Downloaded from SFTP: {remote_path} -> {local_path}"
                            )
                            summary["new_files"] += 1
                            summary["new_filenames"].append(name)
                        logger.log_agnostic(
                            "INFO",
                            f"Completed directory scan for {remote_dir}",
                        )
                    finally:
                        sftp.close()
                        logger.log_agnostic("INFO", f"SFTP session closed for host {host}")

            if summary["new_files"]:
                summary["run_status"] = "new_files_downloaded"
                message = f"Downloaded {summary['new_files']} new SFTP file(s)."
            else:
                summary["run_status"] = "no_new_files"
                message = "No new SFTP files to download."

            logger.log_agnostic(
                "INFO",
                "SFTP download cycle complete; files downloaded"
                if summary["new_files"]
                else "SFTP download cycle complete; no new files",
            )
            return {"status": "success", "message": message, "data": summary}
        except Exception as exc:  # noqa: BLE001
            summary["run_status"] = "error"
            summary["error"] = str(exc)
            logger.log_agnostic("ERROR", f"SFTP download error: {exc}")
            return {
                "status": "error",
                "message": f"SFTP download failed: {exc}",
                "data": summary,
            }
