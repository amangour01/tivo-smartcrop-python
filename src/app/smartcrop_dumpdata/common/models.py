"""Shared data structures for the dump data service."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class DumpDataConfig:
    """Runtime configuration for CSV generation and SFTP uploads."""

    local_path: str
    program_filename: str
    aspect_filename: str
    summary_filename: str
    audit_filename: str
    ftp_host: str
    ftp_port: int
    ftp_remote_dir: str
    ftp_audit_dir: str
    ftp_audit_port: int
    ftp_username_b64: str
    ftp_password_b64: str
