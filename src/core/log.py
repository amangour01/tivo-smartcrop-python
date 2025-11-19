"""
This module provides a custom JSON logger for logging messages in a structured format.
It uses the logging library to log messages to a file and a rotating file handler to
rotate the log file at a specified interval.
"""

import logging
import json
from decimal import Decimal
from datetime import datetime, timezone
import os
import time
from pathlib import Path
from logging.handlers import TimedRotatingFileHandler
from dataclasses import dataclass
from uuid import UUID
from src.common.context import get_context
from src.settings.aws_config import get_s3_logs_bucket
import watchtower
import boto3


class UUIDEncoder(json.JSONEncoder):
    """Custom JSON encoder that can handle UUID objects."""

    def default(self, obj):
        """Convert UUID objects to strings during JSON serialization.

        Args:
            obj: The object to serialize

        Returns:
            str: String representation of UUID if obj is UUID
            Any: Original object if not UUID, letting parent class handle serialization
        """
        if isinstance(obj, UUID):
            return str(obj)
        if isinstance(obj, Decimal):
            return str(obj)  # Convert Decimal to string to avoid precision loss
        return super().default(obj)


def convert_uuids(obj):
    """Recursively convert UUID objects to strings in nested data structures.

    Args:
        obj: The object to process, can be dict, list, UUID or other types

    Returns:
        Any: The processed object with all UUIDs converted to strings
    """
    if isinstance(obj, dict):
        return {key: convert_uuids(value) for key, value in obj.items()}
    elif isinstance(obj, list):
        return [convert_uuids(item) for item in obj]
    elif isinstance(obj, UUID):
        return str(obj)
    return obj


def get_app_secrets():
    """Load application secrets directly from the .secrets.yml file.

    Returns:
        dict: Dictionary containing application secrets loaded from YAML file.
    """
    import yaml

    with open("secrets/.secrets.yml", "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


@dataclass
class CustomJSONFormatter(logging.Formatter):
    """
    Custom JSON formatter for logging messages.
    """

    def format(self, record):
        """Format the log record as a JSON string.

        Args:
            record (logging.LogRecord): The log record to be formatted.

        Returns:
            str: A JSON string containing the formatted log record with timestamp,
                level, message, context, and any extra fields.
        """
        # Get current time in milliseconds
        current_utc_time_ms_filesystem = int(time.time() * 1000)

        # Get level name
        level = record.levelname

        # Get logger name
        name = record.name

        # Retrieve context from contextvar
        context = get_context() or {}
        context_info = {
            "job_id": context.get("job_id"),
            "request_id": context.get("request_id"),
            "parent_request_id": context.get("parent_request_id"),
            "step_number": context.get("step_number"),
            "function_name": context.get("function", {}).get("name"),
        }

        # Get any extra fields passed in the record
        extra_fields = {}
        for key, value in record.__dict__.items():
            if key not in [
                'msg',
                'args',
                'exc_info',
                'exc_text',
                'levelno',
                'levelname',
                'pathname',
                'filename',
                'module',
                'lineno',
                'funcName',
                'created',
                'msecs',
                'relativeCreated',
                'thread',
                'threadName',
                'processName',
                'process',
                'message',
                'name',
            ]:
                extra_fields[key] = value

        # Convert any UUIDs in extra_fields to strings
        extra_fields = convert_uuids(extra_fields)
        context_info = convert_uuids(context_info)  # Also convert context UUIDs

        # Parse the message as JSON if it's a string
        try:
            message_dict = json.loads(record.getMessage())
            message_dict = convert_uuids(message_dict)  # Convert message UUIDs
        except json.JSONDecodeError:
            message_dict = {"default": record.getMessage()}

        log_record = {
            "time": current_utc_time_ms_filesystem,
            "name": name,
            "level": level,
            "context": context_info,
            "message": message_dict,
            "extra_fields": extra_fields,
        }

        return json.dumps(log_record, cls=UUIDEncoder)


class NameFilter(logging.Filter):
    """
    Filter to exclude log records from specified logger names.
    """

    FILTERED_NAMES = {'xmlschema', 'werkzeug'}

    def filter(self, record):
        """
        Filter log records based on logger name.

        Args:
            record (LogRecord): The log record to be filtered.

        Returns:
            bool: True if the record should be logged, False if it should be filtered out.
        """
        return record.name not in self.FILTERED_NAMES


class S3Handler(TimedRotatingFileHandler):
    """Handler for uploading logs to S3 when they are rotated."""

    def __init__(
        self,
        filename,
        s3_uri,
        when='D',
        interval=1,
        backupCount=0,  # noqa N803
        encoding=None,
        delay=False,
        utc=False,
        atTime=None,  # noqa N803
    ):
        """
        Initialize the handler.

        Args:
            filename (str): Local log file path
            s3_uri (str): S3 URI where logs will be uploaded
            when (str): Rotation interval type ('S', 'M', 'H', 'D')
            interval (int): Interval count
            backupCount (int): Number of backup files to keep
            encoding (str): File encoding
            delay (bool): Delay file creation until first log
            utc (bool): Use UTC time
            atTime (datetime.time): Specific time for rotation
        """
        super().__init__(
            filename,
            when=when,
            interval=interval,
            backupCount=backupCount,
            encoding=encoding,
            delay=delay,
            utc=utc,
            atTime=atTime,
        )
        self.s3_uri = s3_uri

    def doRollover(self):  # noqa N803
        """
        Do a rollover, as described in TimedRotatingFileHandler.
        After rotation, upload the log file to S3.

        Returns:
            None: The function performs file rotation and S3 upload operations
            but does not return any value.
        """
        # Get S3 bucket configuration
        s3_bucket = get_s3_logs_bucket()
        if not s3_bucket:
            logging.error(
                "Failed to upload log file to S3: " "No S3 bucket configured",
                extra={"local_file": self.baseFilename},
            )
            return super().doRollover()

        self.s3_uri = s3_bucket

        # Perform normal file rotation
        super().doRollover()

        # Upload the rotated file to S3
        if os.path.exists(self.baseFilename):
            try:
                # Generate S3 key with timestamp
                timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

                # Parse S3 URI to get bucket and path
                s3_parts = self.s3_uri.replace('s3://', '').split('/', 1)
                bucket = s3_parts[0]

                # Ensure clean filename with forward slashes
                base_filename = os.path.basename(self.baseFilename)

                # Construct the S3 key with timestamp in xperi-log-files folder
                s3_key = f"xperi-log-files/{timestamp}_{base_filename}"

                # Add bucket prefix
                full_s3_uri = f"s3://{bucket}/{s3_key}"

                # Validate S3 key format
                if '//' in full_s3_uri.replace('s3://', ''):
                    raise ValueError(
                        f"Invalid S3 key format - contains double slashes: {full_s3_uri}"
                    )
                if '\\' in full_s3_uri:
                    raise ValueError(
                        f"Invalid S3 key format - contains backslashes: {full_s3_uri}"
                    )

                # Upload to S3
                from src.cloud_services.aws.aws_wrapper import aws__boto_wrapper

                aws__boto_wrapper.upload_to_s3(self.baseFilename, full_s3_uri)

                logging.info(
                    f"Successfully uploaded log file to S3: {full_s3_uri}",
                    extra={"local_file": self.baseFilename, "s3_uri": full_s3_uri},
                )
            except Exception as e:  # noqa BLE001
                logging.error(
                    f"Failed to upload log file to S3: {str(e)}",
                    extra={
                        "error": str(e),
                        "local_file": self.baseFilename,
                        "s3_uri": self.s3_uri,
                    },
                )


@dataclass
class JSONLogger:
    """
    Custom JSON logger for logging messages in a structured format.
    """

    log_group_name: str = None  # Reserved for future implementation
    testing: bool = False

    def __init__(self, *, log_group_name=None, testing=False, cloud_logging=False):
        """Initialize the JSONLogger.

        Initializes a JSON-formatted logger with default configuration.
        """
        self.cloud_logging = cloud_logging
        self.json_logger = None
        deployment_environment = os.getenv("DEPLOYMENT_CONFIG__ENVIRONMENT")
        if deployment_environment == "dev":
            self.cloud_logging = False
            self.log_group_name = "dev--xperi"
        elif deployment_environment == "uat":
            self.cloud_logging = False
            self.log_group_name = "uat--xperi"
        else:
            self.cloud_logging = False
            self.log_group_name = "prod--xperi"
        self.testing = testing
        self.setup_logger()

    def setup_logger(self):
        """
        Setup the logger with the specified log file prefix and location.
        """
        # Use a named logger instead of root logger
        json_logger = logging.getLogger('consolidated_microservices')
        json_logger.setLevel(logging.INFO)
        json_logger.propagate = False

        # Remove any existing handlers to prevent duplicates
        json_logger.handlers = []

        # Console handler
        console_handler = logging.StreamHandler()
        console_handler.setLevel(logging.INFO)
        console_handler.setFormatter(
            logging.Formatter("%(asctime)s || %(name)s || %(levelname)s || %(message)s")
        )

        # Create logs folder
        Path('logs').mkdir(parents=True, exist_ok=True)

        # Get current UTC time with milliseconds resolution
        current_utc_time_ms_filesystem = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%f")[
            :-3
        ]

        # Add testing prefix if in testing mode
        prefix = "testing-" if self.testing else ""

        # Local file handler with S3 upload capability
        log_filename = os.path.join(
            'logs',
            f"{prefix}consolidated_microservices_log-{current_utc_time_ms_filesystem}.jsonl",
        )

        # Get initial S3 bucket configuration
        s3_bucket = get_s3_logs_bucket()
        if not s3_bucket:
            logging.warning("Warning: S3 bucket not configured for log uploads")

        handler_timed_rotating = S3Handler(
            filename=log_filename,
            s3_uri=s3_bucket
            or "s3://not-configured/logs/",  # Will be updated during rollover if needed
            when='D',
            interval=1,  # Daily rotation
            backupCount=120,
        )
        handler_timed_rotating.setFormatter(CustomJSONFormatter())

        # Add filter to exclude unwanted logger messages
        name_filter = NameFilter()
        handler_timed_rotating.addFilter(name_filter)
        console_handler.addFilter(name_filter)

        json_logger.addHandler(handler_timed_rotating)
        json_logger.addHandler(console_handler)

        # LOG ONLY IF self.cloud_logging IS TRUE
        if self.cloud_logging:
            # CloudWatch handler
            app_secrets = get_app_secrets()
            cloudwatch_handler = watchtower.CloudWatchLogHandler(
                boto3_client=boto3.client(
                    'logs',
                    aws_access_key_id=app_secrets['aws_config']['service_accounts'][0][
                        'access_key'
                    ],
                    aws_secret_access_key=app_secrets['aws_config']['service_accounts'][0][
                        'secret_access_key'
                    ],
                    region_name=app_secrets['aws_config']['service_accounts'][0]['region_name'],
                ),
                log_group=self.log_group_name,
                log_stream_name=f"log--consolidated_microservices--{current_utc_time_ms_filesystem}",
            )
            cloudwatch_handler.setFormatter(CustomJSONFormatter())
            cloudwatch_handler.addFilter(name_filter)
            json_logger.addHandler(cloudwatch_handler)

        self.json_logger = json_logger

    def log_agnostic(self, level, message, extra_fields=None):
        """
        Log a message with the specified level.

        Args:
            level (str): The level of the log message.
            message (str): The message to log.
            extra_fields (dict): The extra fields to include in the log message.
        """
        if level == 'INFO':
            self.json_logger.info(message, extra=extra_fields)
        elif level == 'WARNING':
            self.json_logger.warning(message, extra=extra_fields)
        elif level == 'ERROR':
            self.json_logger.error(message, extra=extra_fields)
        elif level == 'CRITICAL':
            self.json_logger.critical(message, extra=extra_fields)
        else:
            raise ValueError("Invalid log level")


# Usage example
logger = JSONLogger()
logger.log_agnostic(level="INFO", message="Logger initialized...")
