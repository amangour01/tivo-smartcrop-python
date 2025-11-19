"""
Utilities for handling cloud storage operations and local file management.
Provides high-level functions for downloading and managing files from cloud storage.
"""

import os
from typing import Optional
from src.settings.config import app_settings
from src.core.log import logger
from src.common.exceptions import OperationalError
from src.cloud_services.aws.aws_wrapper import AWSBotoWrapper

# Initialize AWS wrapper
aws_wrapper = AWSBotoWrapper()


class StorageError(OperationalError):
    """Raised when storage operations fail."""

    def __init__(self, message: Optional[str] = None, details: Optional[dict] = None):
        """Initialize storage error.

        Args:
            message (str, optional): Error message. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "Storage operation failed", details)


def get_processing_path(request_id: str) -> str:
    """Get path for processing files for a request.

    Args:
        request_id (str): Unique request identifier

    Returns:
        str: Absolute path to the processing directory for this request

    Raises:
        StorageError: If unable to create or access processing directory
    """
    try:
        # Get base directory from config
        base_dir = app_settings['processing_middleware']['middleware']

        # Create absolute path
        if not os.path.isabs(base_dir):
            # If relative path, make it absolute from project root
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            base_dir = os.path.join(project_root, base_dir)

        # Create request-specific directory
        request_dir = os.path.join(base_dir, request_id)

        # Ensure directory exists
        os.makedirs(request_dir, exist_ok=True)

        # Verify we can write to it
        if not os.access(request_dir, os.W_OK):
            raise StorageError(
                "Processing directory is not writable", details={"path": request_dir}
            )

        return request_dir

    except KeyError as e:
        raise StorageError(
            "Missing required configuration", details={"missing_key": str(e)}
        ) from e
    except OSError as e:
        raise StorageError(
            "Failed to create processing directory", details={"path": request_dir, "error": str(e)}
        ) from e


async def handle_s3_file(s3_uri: str, local_path: str) -> str:
    """Handle S3 file download and processing.

    Args:
        s3_uri (str): S3 URI to the file (e.g. 's3://bucket/path/file.txt')
        local_path (str): Local path where to save the file

    Returns:
        str: Local path to downloaded file

    Raises:
        StorageError: If download or local storage operations fail
    """
    try:
        # Ensure s3_uri is a valid S3 URI
        if not s3_uri.startswith('s3://'):
            s3_uri = f"s3://{s3_uri}"

        # Ensure the directory exists
        os.makedirs(os.path.dirname(local_path), exist_ok=True)

        # Log download attempt
        logger.log_agnostic(
            level="INFO",
            message="Starting file download from S3",
            extra_fields={"s3_path": s3_uri, "local_path": local_path},
        )

        # Download file - removed await since download_s3_file is synchronous
        local_file = aws_wrapper.download_s3_file(s3_uri, local_path)

        return local_file

    except Exception as e:  # noqa: BLE001
        raise StorageError(
            "Failed to handle S3 file",
            details={"s3_uri": s3_uri, "error": str(e)},
        ) from e
