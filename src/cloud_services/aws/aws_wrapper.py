"""
This module provides a wrapper class for interacting with AWS services using Boto3.
It includes functionalities for extracting tables from PDF files using Amazon Textract,
handling AWS credentials, and setting up necessary AWS clients.
"""

import boto3
from botocore.exceptions import NoCredentialsError, PartialCredentialsError, ClientError
from fastapi.responses import JSONResponse
from src.core.log import logger
import json
from src.utils.utils import traceback_to_dict
from src.common.exceptions import (
    AppBaseError,
    ConfigurationError,
    OperationalError,
)
import sys
from src.settings.config import app_secrets, app_settings
import os
import logging
from contextlib import suppress
from typing import List, Dict, Any

# Set the logging level for the botocore.credentials logger
logging.getLogger('botocore.credentials').setLevel(logging.WARNING)


class AWSConnectionError(OperationalError):
    """Raised when AWS connection or authentication fails."""

    def __init__(self, message=None, details=None):
        """Initialize AWS service error.

        Args:
            message (str, optional): AWS connection error details. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "AWS connection failed", details)


class AWSConfigurationError(ConfigurationError):
    """Raised when AWS configuration is invalid or missing."""

    def __init__(self, message=None, details=None):
        """
        Initialize AWS configuration error.

        Args:
            message (str, optional): AWS config error message. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "Invalid AWS configuration", details)


class AWSS3Error(OperationalError):
    """Raised when S3 operations fail."""

    def __init__(self, message=None, details=None):
        """
        Initialize S3 error.

        Args:
            message (str, optional): S3 operation error message. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "S3 operation failed", details)


class AWSBotoWrapper:
    """
    A wrapper class for interacting with AWS services using Boto3.
    """

    def __init__(self):
        """
        Initialize the AWSBotoWrapper with AWS credentials and clients.
        """
        self.aws_config = app_secrets.get('aws_config', {})

        # Get AWS account ID from environment
        aws_account_id = "565393058774"
        if not aws_account_id:
            raise AWSConfigurationError("AWS account ID not found in environment variables")

        if aws_account_id != "565393058774":
            raise AWSConfigurationError(
                f"AWS account ID {aws_account_id} is not supported.",
                "Only account 565393058774 is configured.",
            )

        self.account_id = aws_account_id
        self.aws_access_key, self.aws_secret_key, self.region_name = self.get_aws_credentials()

        try:
            self.boto3_session = boto3.Session(
                aws_access_key_id=self.aws_access_key,
                aws_secret_access_key=self.aws_secret_key,
                region_name=self.region_name,
            )
            self.sts_client = self.boto3_session.client('sts')
            self.is_session_valid = self.check_aws_credentials()

            if not self.is_session_valid:
                raise AWSConnectionError("AWS service credentials are not valid")

            os.environ['AWS_ACCESS_KEY_ID'] = self.aws_access_key
            os.environ['AWS_SECRET_ACCESS_KEY'] = self.aws_secret_key
            self.textract_client = boto3.client(
                'textract',
                region_name=self.region_name,
            )
            self.s3_client = boto3.client(
                's3',
                aws_access_key_id=self.aws_access_key,
                aws_secret_access_key=self.aws_secret_key,
            )
        except (NoCredentialsError, PartialCredentialsError) as e:
            raise AWSConnectionError(
                "AWS credentials are missing or invalid", details={"error": str(e)}
            ) from e
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_msg = e.response['Error']['Message']
            raise AWSConnectionError(
                "AWS client error", details={"error_code": error_code, "error_message": error_msg}
            ) from e
        except AppBaseError:
            raise
        except Exception as e:  # noqa: BLE001
            raise AWSConfigurationError(
                "Failed to initialize AWS client", details={"error": str(e)}
            ) from e

    def check_aws_credentials(self):
        """
        Check if the provided AWS credentials are valid.
        Returns:
            bool: True if valid, False otherwise
        """
        try:
            self.sts_client.get_caller_identity()
            logger.log_agnostic(level='INFO', message='AWS service credentials are valid')
            return True
        except (NoCredentialsError, PartialCredentialsError) as e:
            logger.log_agnostic(
                level='ERROR', message='AWS service credentials are not provided or incomplete'
            )
            raise AWSConnectionError(
                "AWS credentials are missing or incomplete", details={"error": str(e)}
            ) from e
        except ClientError as e:
            error_code = e.response['Error']['Code']
            if error_code == 'InvalidClientTokenId':
                msg = 'Invalid AWS access key'
            elif error_code == 'SignatureDoesNotMatch':
                msg = 'Invalid AWS secret key'
            else:
                msg = 'Invalid AWS credentials'

            logger.log_agnostic(level='ERROR', message=msg)
            raise AWSConnectionError(msg, details={"error_code": error_code}) from e
        except AppBaseError:
            raise
        except Exception as e:  # noqa: BLE001
            traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
            logger.log_agnostic(level="ERROR", message=traceback_json)
            raise AWSConfigurationError(
                "Failed to verify AWS credentials", details={"error": str(e)}
            ) from e

    def get_aws_credentials(self):
        """
        Get the AWS credentials for a given account ID.
        Returns:
            access_key: str
            secret_key: str
            region_name: str
        """
        try:
            service_accounts = self.aws_config.get('service_accounts', [])
            for account in service_accounts:
                if account.get('account_id') == self.account_id:
                    access_key = account.get('access_key')
                    secret_key = account.get('secret_access_key')
                    region_name = account.get('region_name')
                    if not all([access_key, secret_key, region_name]):
                        raise AWSConfigurationError(
                            "Missing required AWS credentials",
                            details={
                                "account_id": self.account_id,
                                "missing": [
                                    k
                                    for k, v in {
                                        "access_key": access_key,
                                        "secret_key": secret_key,
                                        "region_name": region_name,
                                    }.items()
                                    if not v
                                ],
                            },
                        )
                    return access_key, secret_key, region_name

            raise AWSConfigurationError(
                "Account ID not found in configuration", details={"account_id": self.account_id}
            )
        except AppBaseError:
            raise
        except Exception as e:  # noqa: BLE001
            raise AWSConfigurationError(
                "Failed to get AWS credentials", details={"error": str(e)}
            ) from e

    def get_s3_uri(self, bucket_name: str) -> str:
        """
        Get S3 URI for a bucket.

        Args:
            bucket_name (str): Name of the S3 bucket.

        Returns:
            str: S3 URI in the format 's3://{bucket_name}'.
        """
        try:
            s3_buckets = app_settings.get('aws_config', []).get('s3_buckets', {})
            for bucket in s3_buckets:
                if bucket.get('bucket_name') == bucket_name:
                    uri = bucket.get('s3_uri')
                    if not uri:
                        raise AWSS3Error(
                            "S3 URI not found for bucket", details={"bucket_name": bucket_name}
                        )
                    return uri

            raise AWSS3Error(
                "Bucket not found in configuration", details={"bucket_name": bucket_name}
            )
        except AppBaseError:
            raise
        except Exception as e:  # noqa: BLE001
            raise AWSConfigurationError(
                "Failed to get S3 URI", details={"bucket_name": bucket_name, "error": str(e)}
            ) from e

    def list_s3_folders(self, s3_uri: str) -> list[str]:
        """
        List folders in an S3 bucket path.

        Args:
            s3_uri (str): S3 URI to list folders from (e.g., 's3://bucket/path').

        Returns:
            list: List of folder names in the specified S3 path.
        """
        try:
            if not s3_uri.startswith("s3://"):
                raise AWSS3Error(
                    "Invalid S3 URI format",
                    details={"uri": s3_uri, "expected_format": "s3://<bucket>/<prefix>"},
                )

            s3_uri_parts = s3_uri[5:].split('/', 1)
            bucket_name = s3_uri_parts[0]
            prefix = s3_uri_parts[1] if len(s3_uri_parts) > 1 else ''

            try:
                response = self.s3_client.list_objects_v2(
                    Bucket=bucket_name, Prefix=prefix, Delimiter='/'
                )
            except ClientError as e:
                error_code = e.response['Error']['Code']
                error_msg = e.response['Error']['Message']
                raise AWSS3Error(
                    "Failed to list S3 folders",
                    details={
                        "bucket": bucket_name,
                        "prefix": prefix,
                        "error_code": error_code,
                        "error_message": error_msg,
                    },
                ) from e

            if 'CommonPrefixes' in response:
                return [prefix['Prefix'] for prefix in response['CommonPrefixes']]

            logger.log_agnostic(level="INFO", message=f"No folders found for {s3_uri}")
            return []

        except AppBaseError:
            raise
        except Exception as e:  # noqa: BLE001
            raise AWSS3Error(
                "Unexpected error listing S3 folders", details={"uri": s3_uri, "error": str(e)}
            ) from e

    def _validate_s3_uri(self, s3_uri: str) -> tuple[str, str]:
        """
        Validate S3 URI format and extract bucket and key.

        Args:
            s3_uri (str): S3 URI to validate

        Returns:
            tuple[str, str]: Bucket name and S3 key

        Raises:
            AWSS3Error: If URI format is invalid
        """
        if not s3_uri.startswith("s3://"):
            raise AWSS3Error(
                "Invalid S3 URI format",
                details={"uri": s3_uri, "expected_format": "s3://<bucket>/<prefix>"},
            )

        s3_uri_parts = s3_uri[5:].split('/', 1)
        if len(s3_uri_parts) < 2:
            raise AWSS3Error(
                "Invalid S3 URI: missing key",
                details={"uri": s3_uri},
            )

        return s3_uri_parts[0], s3_uri_parts[1]

    def _perform_download(self, bucket_name: str, s3_key: str, local_path: str) -> None:
        """
        Perform the actual S3 download operation.

        Args:
            bucket_name (str): S3 bucket name
            s3_key (str): S3 object key
            local_path (str): Local path to save file

        Raises:
            AWSS3Error: If download fails
        """
        try:
            self.s3_client.download_file(
                Bucket=bucket_name,
                Key=s3_key,
                Filename=local_path,
            )
        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_msg = e.response['Error']['Message']
            raise AWSS3Error(
                "Failed to download S3 file",
                details={
                    "bucket": bucket_name,
                    "key": s3_key,
                    "error_code": error_code,
                    "error_message": error_msg,
                },
            ) from e

    def download_s3_file(self, s3_uri: str, local_path: str) -> str:
        """
        Download file from S3 to local path.

        Args:
            s3_uri (str): S3 URI (e.g., 's3://bucket/path/to/file.xml')
            local_path (str): Local path to save file

        Returns:
            str: Path to downloaded file

        Raises:
            AWSS3Error: If download fails or S3 URI is invalid
            OSError: If local path is invalid or not accessible
        """
        try:
            # Create directory if it doesn't exist
            os.makedirs(os.path.dirname(local_path), exist_ok=True)

            # Validate and parse S3 URI
            bucket_name, s3_key = self._validate_s3_uri(s3_uri)

            # Log download attempt
            logger.log_agnostic(
                level="INFO",
                message="Attempting to download S3 file",
                extra_fields={"bucket": bucket_name, "key": s3_key, "local_path": local_path},
            )

            # Perform download
            self._perform_download(bucket_name, s3_key, local_path)

            # Verify file was downloaded
            if not os.path.exists(local_path):
                raise AWSS3Error(
                    "File download failed: file not found at destination",
                    details={"local_path": local_path, "s3_uri": s3_uri},
                )

            # Get and log file size
            file_size = os.path.getsize(local_path)
            logger.log_agnostic(
                level="INFO",
                message="Successfully downloaded S3 file",
                extra_fields={
                    "bucket": bucket_name,
                    "key": s3_key,
                    "local_path": local_path,
                    "size_bytes": file_size,
                },
            )

            return local_path

        except AWSS3Error:
            # Clean up local file if it exists
            if os.path.exists(local_path):
                try:
                    os.remove(local_path)
                except OSError as e:
                    logger.log_agnostic(
                        level="WARNING",
                        message="Failed to cleanup local file after failed download",
                        extra_fields={"local_path": local_path, "error": str(e)},
                    )
            raise
        except Exception as e:  # noqa: BLE001
            # Clean up and wrap any other exceptions
            if os.path.exists(local_path):
                with suppress(OSError):
                    os.remove(local_path)
            raise AWSS3Error(
                "Unexpected error downloading S3 file",
                details={"uri": s3_uri, "local_path": local_path, "error": str(e)},
            ) from e

    def upload_to_s3(self, local_file: str, s3_uri: str) -> None:
        """
        Upload a local file to S3.

        Args:
            local_file (str): Path to the local file
            s3_uri (str): S3 URI (e.g., 's3://bucket/path/to/file')

        Raises:
            AWSS3Error: If upload fails, S3 URI is invalid, or local file is inaccessible
            OSError: If local file is not accessible
        """
        if not local_file or not s3_uri:
            raise AWSS3Error(
                "Invalid parameters", details={"local_file": local_file, "s3_uri": s3_uri}
            )

        # Validate local file first
        if not os.path.isfile(local_file):
            raise AWSS3Error("Local file does not exist", details={"local_file": local_file})

        try:
            # Get file size for logging
            file_size = os.path.getsize(local_file)

            # Validate and parse S3 URI
            bucket_name, s3_key = self._validate_s3_uri(s3_uri)

            # Normalize path to use forward slashes and remove leading slash
            s3_key = s3_key.replace('\\', '/').lstrip('/')

            logger.log_agnostic(
                level="INFO",
                message="Attempting to upload file to S3",
                extra_fields={
                    "local_file": local_file,
                    "bucket": bucket_name,
                    "key": s3_key,
                    "size_bytes": file_size,
                },
            )

            # Check if we have access to the bucket before attempting upload
            try:
                self.s3_client.head_bucket(Bucket=bucket_name)
            except ClientError as e:
                error_code = e.response.get('Error', {}).get('Code', 'Unknown')
                if error_code in ['403', '404']:
                    raise AWSS3Error(
                        "No access to S3 bucket",
                        details={"bucket": bucket_name, "error_code": error_code},
                    ) from e
                raise

            # Perform the upload
            self.s3_client.upload_file(Filename=local_file, Bucket=bucket_name, Key=s3_key)

            logger.log_agnostic(
                level="INFO",
                message="Successfully uploaded file to S3",
                extra_fields={
                    "local_file": local_file,
                    "bucket": bucket_name,
                    "key": s3_key,
                    "size_bytes": file_size,
                },
            )

        except OSError as e:
            raise AWSS3Error(
                "Failed to access local file", details={"local_file": local_file, "error": str(e)}
            ) from e

        except ClientError as e:
            error_code = e.response.get('Error', {}).get('Code', 'Unknown')
            error_msg = e.response.get('Error', {}).get('Message', 'Unknown error')
            raise AWSS3Error(
                "Failed to upload file to S3",
                details={
                    "local_file": local_file,
                    "bucket": bucket_name,
                    "key": s3_key,
                    "error_code": error_code,
                    "error_message": error_msg,
                },
            ) from e

        except AWSS3Error:
            # Re-raise AWSS3Error without wrapping
            raise

        except Exception as e:  # noqa BLE001
            raise AWSS3Error(
                "Unexpected error uploading file to S3",
                details={"local_file": local_file, "s3_uri": s3_uri, "error": str(e)},
            ) from e

    def upload_folder_to_s3(self, local_folder: str, s3_uri_base: str) -> Dict[str, Any]:
        """Upload an entire folder structure to S3.

        Args:
            local_folder: Local folder path to upload
            s3_uri_base: Base S3 URI where the folder should be uploaded

        Returns:
            Dict containing:
                - uploaded_files: List of uploaded file S3 URIs
                - failed_files: List of files that failed to upload
                - total_files: Total number of files processed

        Raises:
            AWSS3Error: If upload fails or S3 URI is invalid
        """
        try:
            # Parse S3 URI
            if not s3_uri_base.startswith('s3://'):
                raise AWSS3Error("Invalid S3 URI format", details={"s3_uri": s3_uri_base})

            bucket_name = s3_uri_base.split('/')[2]
            s3_prefix = '/'.join(s3_uri_base.split('/')[3:])

            # Validate local folder exists
            if not os.path.isdir(local_folder):
                raise AWSS3Error(
                    "Local folder does not exist", details={"local_folder": local_folder}
                )

            logger.log_agnostic(
                level="INFO",
                message="Starting folder upload to S3",
                extra_fields={"local_folder": local_folder, "s3_uri_base": s3_uri_base},
            )

            uploaded_files = []
            failed_files = []
            total_files = 0

            # Walk through the folder structure
            for root, _, files in os.walk(local_folder):
                for file in files:
                    total_files += 1
                    local_file = os.path.join(root, file)

                    # Calculate relative path from base folder
                    rel_path = os.path.relpath(local_file, local_folder)

                    # Construct S3 key preserving folder structure
                    s3_key = os.path.join(s3_prefix, rel_path).replace('\\', '/')

                    try:
                        # Upload file
                        self.s3_client.upload_file(
                            Filename=local_file, Bucket=bucket_name, Key=s3_key
                        )
                        uploaded_files.append(f"s3://{bucket_name}/{s3_key}")

                        logger.log_agnostic(
                            level="INFO",
                            message="Successfully uploaded file",
                            extra_fields={
                                "local_file": local_file,
                                "s3_uri": f"s3://{bucket_name}/{s3_key}",
                            },
                        )
                    except Exception as e:  # noqa: BLE001
                        failed_files.append({"local_file": local_file, "error": str(e)})
                        logger.log_agnostic(
                            level="ERROR",
                            message=f"Failed to upload file: {str(e)}",
                            extra_fields={"local_file": local_file, "s3_key": s3_key},
                        )

            result = {
                "uploaded_files": uploaded_files,
                "failed_files": failed_files,
                "total_files": total_files,
                "success_count": len(uploaded_files),
                "failure_count": len(failed_files),
            }

            logger.log_agnostic(
                level="INFO", message="Completed folder upload to S3", extra_fields=result
            )

            return result

        except Exception as e:  # noqa: BLE001
            error_details = {
                "error": str(e),
                "traceback": traceback_to_dict(sys.exc_info()),
                "local_folder": local_folder,
                "s3_uri_base": s3_uri_base,
            }
            logger.log_agnostic(
                level="ERROR",
                message="Failed to upload folder structure to S3",
                extra_fields=error_details,
            )
            raise AWSS3Error(
                "Failed to upload folder structure to S3", details=error_details
            ) from e

    def get_download_url(self, bucket_name: str, s3_key: str) -> JSONResponse:
        """
        Generate a pre-signed URL for direct S3 download.

        Args:
            bucket_name (str): Name of the S3 bucket
            s3_key (str): Key of the S3 object to download

        Returns:
            JSONResponse: Response containing the pre-signed URL and expiration time

        Raises:
            AWSS3Error: If generating the pre-signed URL fails
        """
        try:
            # Validate parameters
            if not bucket_name or not s3_key:
                raise AWSS3Error(
                    "Missing required parameters",
                    details={"bucket_name": bucket_name, "s3_key": s3_key},
                )

            # Log the request
            logger.log_agnostic(
                level="INFO",
                message="Generating pre-signed download URL",
                extra_fields={"bucket": bucket_name, "key": s3_key},
            )

            # Create a new S3 client with explicit credentials
            s3_client = boto3.client(
                's3',
                aws_access_key_id=self.aws_access_key,
                aws_secret_access_key=self.aws_secret_key,
                region_name=self.region_name,
            )

            # Generate pre-signed URL (expires in 10 seconds)
            url = s3_client.generate_presigned_url(
                "get_object", Params={"Bucket": bucket_name, "Key": s3_key}, ExpiresIn=10
            )

            # Log success
            logger.log_agnostic(
                level="INFO",
                message="Successfully generated pre-signed download URL",
                extra_fields={"bucket": bucket_name, "key": s3_key},
            )

            return JSONResponse(
                {"status": "success", "download_url": url, "expires_in_seconds": 10}
            )
        except ClientError as e:
            traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
            logger.log_agnostic(level="ERROR", message=traceback_json)
            raise AWSS3Error(
                "Failed to generate pre-signed URL",
                details={"bucket": bucket_name, "key": s3_key},
            ) from e
        except Exception as e:  # noqa: BLE001
            traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
            logger.log_agnostic(level="ERROR", message=traceback_json)
            raise AWSS3Error(
                "Unexpected error generating pre-signed URL",
                details={"bucket": bucket_name, "key": s3_key, "error": str(e)},
            ) from e

    def list_s3_objects(self, bucket_name: str, prefix: str) -> list:
        """
        List all objects in an S3 bucket with the given prefix.

        Args:
            bucket_name (str): Name of the S3 bucket
            prefix (str): Prefix/folder path to list objects from

        Returns:
            list: List of object keys in the specified prefix

        Raises:
            AWSS3Error: If listing objects fails
        """
        try:
            # Ensure prefix ends with a slash if it's meant to be a folder
            if prefix and not prefix.endswith('/'):
                prefix += '/'

            objects = []
            paginator = self.s3_client.get_paginator('list_objects_v2')

            # Use pagination to handle large folders
            for page in paginator.paginate(Bucket=bucket_name, Prefix=prefix):
                if 'Contents' in page:
                    for obj in page['Contents']:
                        # Skip the folder itself
                        if obj['Key'] != prefix:
                            objects.append(obj['Key'])

            return objects

        except ClientError as e:
            error_code = e.response['Error']['Code']
            error_msg = e.response['Error']['Message']
            raise AWSS3Error(
                "Failed to list S3 objects",
                details={
                    "bucket": bucket_name,
                    "prefix": prefix,
                    "error_code": error_code,
                    "error_message": error_msg,
                },
            ) from e
        except Exception as e:  # noqa: BLE001
            raise AWSS3Error(
                "Unexpected error listing S3 objects",
                details={"bucket": bucket_name, "prefix": prefix, "error": str(e)},
            ) from e

    def get_download_urls_for_folder(self, bucket_name: str, prefix: str) -> JSONResponse:
        """
        Generate pre-signed URLs for all objects in a folder.

        Args:
            bucket_name (str): Name of the S3 bucket
            prefix (str): Prefix/folder path to generate URLs for

        Returns:
            JSONResponse: Response containing object keys and their pre-signed URLs

        Raises:
            AWSS3Error: If generating URLs fails
        """
        try:
            # Get all objects in the folder
            object_keys = self.list_s3_objects(bucket_name, prefix)

            if not object_keys:
                logger.log_agnostic(
                    level="INFO",
                    message="No objects found in the specified S3 folder",
                    extra_fields={"bucket": bucket_name, "prefix": prefix},
                )
                return JSONResponse(
                    {
                        "status": "success",
                        "message": "No files found in folder",
                        "download_urls": {},
                    }
                )

            # Generate pre-signed URLs for each object
            download_urls = {}
            for key in object_keys:
                url = self.s3_client.generate_presigned_url(
                    "get_object", Params={"Bucket": bucket_name, "Key": key}, ExpiresIn=10
                )
                # Use the filename as the key in the result dictionary
                filename = key.split('/')[-1]
                download_urls[filename] = url

            logger.log_agnostic(
                level="INFO",
                message="Successfully generated pre-signed download URLs for folder",
                extra_fields={
                    "bucket": bucket_name,
                    "prefix": prefix,
                    "file_count": len(download_urls),
                },
            )

            return JSONResponse(
                {
                    "status": "success",
                    "download_urls": download_urls,
                    "expires_in_seconds": 10,
                    "file_count": len(download_urls),
                }
            )

        except AWSS3Error:
            raise
        except Exception as e:  # noqa: BLE001
            traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
            logger.log_agnostic(level="ERROR", message=traceback_json)
            raise AWSS3Error(
                "Unexpected error generating pre-signed URLs for folder",
                details={"bucket": bucket_name, "prefix": prefix, "error": str(e)},
            ) from e

    def dynamodb_instance(self):
        """
        Get the DynamoDB instance.

        Returns:
            boto3.dynamodb.service.Resource: The DynamoDB resource.
        """

        return self.boto3_session.resource('dynamodb')

    def _validate_table_exists(self, table_name: str) -> Any:
        """
        Validate that the table exists and is active.

        Args:
            table_name (str): Name of the DynamoDB table

        Returns:
            Table: DynamoDB table object

        Raises:
            ValueError: If table doesn't exist or is not active
        """
        if not table_name or not isinstance(table_name, str):
            raise ValueError("Invalid table name provided")

        dynamodb = self.dynamodb_instance()
        try:
            table = dynamodb.Table(table_name)
            status = table.table_status
            if status != 'ACTIVE':
                raise ValueError(
                    f"Table '{table_name}' exists but is not active (status: {status})"
                )
            return table
        except dynamodb.meta.client.exceptions.ResourceNotFoundException as e:
            raise ValueError(f"Table '{table_name}' does not exist") from e

    def _validate_partition_key(self, table: Any, table_name: str, partition_key: str) -> None:
        """
        Validate that the provided partition key matches the table's partition key.

        Args:
            table: DynamoDB table object
            table_name (str): Name of the DynamoDB table
            partition_key (str): Name of the partition key to validate

        Raises:
            ValueError: If partition key doesn't match
        """
        table_description = table.meta.client.describe_table(TableName=table_name)
        key_schema = table_description['Table']['KeySchema']
        table_partition_key = next(
            (key['AttributeName'] for key in key_schema if key['KeyType'] == 'HASH'), None
        )

        if not table_partition_key:
            raise ValueError(f"Could not find partition key for table '{table_name}'")

        if partition_key != table_partition_key:
            raise ValueError(
                "Provided partition key '{}' does not match table's partition key '{}'".format(
                    partition_key, table_partition_key
                )
            )

    def _delete_single_item(
        self, table: Any, partition_key: str, value: str, batch: Any
    ) -> Dict[str, str]:
        """
        Delete a single item from DynamoDB.

        Args:
            table: DynamoDB table object
            partition_key (str): Name of the partition key
            value (str): Value of the partition key
            batch: DynamoDB batch writer

        Returns:
            Dict with 'status' and optional 'error' message
        """
        try:
            # Query for items with this job_id to get their timestamps
            response = table.query(
                KeyConditionExpression=f"#{partition_key} = :value",
                ExpressionAttributeNames={f"#{partition_key}": partition_key},
                ExpressionAttributeValues={":value": value},
            )

            if not response.get('Items'):
                return {'status': 'failed', 'error': 'Item does not exist'}

            # Delete each item found
            # (there might be multiple items with same job_id but different timestamps)
            for item in response['Items']:
                batch.delete_item(
                    Key={
                        partition_key: value,
                        'timestamp': item['timestamp'],  # Include the sort key
                    }
                )
            return {'status': 'success'}

        except Exception as e:  # noqa: BLE001
            error_msg = str(e)
            if 'ValidationException' in error_msg:
                error_msg = 'Item does not exist'
            return {'status': 'failed', 'error': error_msg}

    def delete_dynamodb_items(
        self, table_name: str, partition_key: str, values: List[str]
    ) -> Dict[str, Any]:
        """
        Delete multiple items from a DynamoDB table based on partition key values.
        Uses batch operations for efficient deletion of large datasets.
        For tables with a composite key (partition key + sort key), this method will
        first query for the items to get their sort key values, then delete using both keys.

        Args:
            table_name (str): Name of the DynamoDB table
            partition_key (str): Name of the partition key
            values (List[str]): List of partition key values to delete

        Returns:
            Dict[str, Any]: Response containing success/failure status for each value

        Raises:
            ValueError: If table_name is invalid, partition_key doesn't exist,
            ValueError: or values list is empty
        """
        if not values:
            raise ValueError("No values provided for deletion")

        # Validate table and get table object
        table = self._validate_table_exists(table_name)

        # Validate partition key
        self._validate_partition_key(table, table_name, partition_key)

        successful = []
        failed = []

        # Process items in batches using batch_writer
        try:
            with table.batch_writer() as batch:
                for value in values:
                    result = self._delete_single_item(table, partition_key, value, batch)
                    if result['status'] == 'success':
                        successful.append(value)
                    else:
                        failed.append({'value': value, 'error': result['error']})

        except Exception as e:  # noqa: BLE001
            # Handle batch operation failures
            error_msg = str(e)
            if 'ValidationException' in error_msg:
                error_msg = 'Item does not exist'

            return {
                'successful': successful,
                'failed': failed + [{'value': 'batch_operation', 'error': error_msg}],
            }

        return {'successful': successful, 'failed': failed}

    def check_dynamodb_permissions(self, table_name):
        """
        Check DynamoDB permissions for read and write operations.

        Args:
            table_name (str): Name of the DynamoDB table to check permissions for.

        Returns:
            dict: Dictionary containing permission status for read and write operations.
                 Format: {"read": bool, "write": bool}
        """
        from decimal import Decimal
        import time

        dynamodb = self.dynamodb_instance()
        permissions = {"read": False, "write": False}

        # Test read permission
        try:
            dynamodb.Table(table_name).scan(Limit=1)
            permissions["read"] = True
            logger.info(f"DynamoDB read permission granted for table {table_name}")
        except ClientError as e:
            logger.error(f"DynamoDB read permission denied for table {table_name}: {str(e)}")

        # Test write permission with a complete schema
        try:
            current_timestamp = int(time.time())
            test_item = {
                "job_id": "permissions_test",
                "status": "test",
                "timestamp": current_timestamp,
                "is_active": True,
                "metadata": {"source": "permissions_check", "version": Decimal('1.0')},
                "tags": {"test"},
                "data_points": {1},
                "parameters": ["test", 123],
            }

            dynamodb.Table(table_name).put_item(Item=test_item)
            permissions["write"] = True
            logger.info(f"DynamoDB write permission granted for table {table_name}")

            # Clean up test item
            dynamodb.Table(table_name).delete_item(Key={"job_id": "permissions_test"})
            logger.debug(f"Cleaned up test item from table {table_name}")
        except ClientError as e:
            logger.error(f"DynamoDB write permission denied for table {table_name}: {str(e)}")

        return permissions

    def sqs_instance(self):
        """
        Get the SQS instance.

        Returns:
            boto3.sqs.service.Resource: The SQS resource.
        """
        return self.boto3_session.resource('sqs')


aws__boto_wrapper = AWSBotoWrapper()
