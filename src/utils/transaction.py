"""Transaction module for handling distributed job queueing between DynamoDB and SQS.

This module provides functionality for atomic transactions between AWS DynamoDB and SQS,
ensuring data consistency and reliable job queueing. It includes retry logic, error handling,
and monitoring capabilities.
"""

import json
import asyncio
import time
from uuid import uuid4
from datetime import datetime
from typing import Dict, Any
from botocore.exceptions import ClientError
from botocore.config import Config
import secrets
from dataclasses import dataclass
from contextlib import asynccontextmanager
from datetime import timezone as tz

from src.common.exceptions import TransactionError, ConfigurationError
from src.core.log import logger
from src.cloud_services.aws.aws_wrapper import aws__boto_wrapper
from src.common.context import request_context
from src.settings.config import aws_service_account


# AWS Limits and Timeouts
MAX_SQS_MESSAGE_SIZE = 262144  # 256 KB
MAX_DYNAMODB_ITEM_SIZE = 409600  # 400 KB
MAX_RETRY_DELAY = 32  # Maximum retry delay in seconds
DEFAULT_TIMEOUT = 30  # Default timeout for AWS operations
MAX_TIMEOUT = 60  # Maximum timeout for AWS operations


@dataclass
class TransactionMetrics:
    """Metrics for transaction monitoring."""

    start_time: float
    end_time: float = 0.0
    retries: int = 0
    dynamodb_latency: float = 0.0
    sqs_latency: float = 0.0

    @property
    def total_duration(self) -> float:
        """Calculate total transaction duration in seconds.

        Returns:
            float: Duration in seconds from start_time to end_time
        """
        return self.end_time - self.start_time if self.end_time else 0.0


@dataclass
class TransactionContext:
    """Context for transaction execution."""

    job_id: str
    job_app: str
    timestamp: str
    metrics: TransactionMetrics
    trace_id: str = ""
    parent_trace_id: str = ""

    def __post_init__(self):
        """Initialize trace_id if not provided during instantiation."""
        if not self.trace_id:
            self.trace_id = str(uuid4())


class DynamoDBError(TransactionError):
    """Raised when DynamoDB operations fail."""

    pass


class SQSError(TransactionError):
    """Raised when SQS operations fail."""

    pass


class CleanupError(TransactionError):
    """Raised when cleanup operations fail."""

    pass


class MessageTooLargeError(TransactionError):
    """Raised when message size exceeds AWS limits."""

    pass


class TimeoutError(TransactionError):
    """Raised when operation times out."""

    pass


def create_aws_config(timeout: int = DEFAULT_TIMEOUT) -> Config:
    """Create AWS client configuration.

    Args:
        timeout: Timeout in seconds

    Returns:
        AWS client configuration
    """
    return Config(
        retries={'max_attempts': 1},  # We handle retries ourselves
        connect_timeout=min(timeout, MAX_TIMEOUT),
        read_timeout=min(timeout, MAX_TIMEOUT),
        max_pool_connections=50,
        tcp_keepalive=True,
    )


def calculate_item_size(item: Dict[str, Any]) -> int:
    """Calculate approximate size of item in bytes.

    Args:
        item: Dictionary to calculate size for

    Returns:
        int: Approximate size in bytes
    """
    try:
        return len(json.dumps(item).encode('utf-8'))
    except (TypeError, ValueError) as e:
        raise MessageTooLargeError(f"Failed to serialize item: {str(e)}") from e


def validate_message_size(message: Dict[str, Any], item: Dict[str, Any]) -> None:
    """Validate message sizes against AWS limits.

    Args:
        message: SQS message to validate
        item: DynamoDB item to validate
    """
    message_size = calculate_item_size(message)
    if message_size > MAX_SQS_MESSAGE_SIZE:
        raise MessageTooLargeError(
            f"SQS message size ({message_size} bytes) exceeds limit ({MAX_SQS_MESSAGE_SIZE} bytes)"
        )

    item_size = calculate_item_size(item)
    if item_size > MAX_DYNAMODB_ITEM_SIZE:
        msg = f"DynamoDB item size ({item_size} bytes) "
        msg += f"exceeds limit ({MAX_DYNAMODB_ITEM_SIZE} bytes)"
        raise MessageTooLargeError(msg)


def validate_config(config: Dict[str, Any]) -> None:
    """Validate AWS configuration structure.

    Args:
        config: AWS configuration dictionary to validate
    """
    required_keys = ['dynamodb', 'sqs_queue', 'dlq_queue']
    missing_keys = [key for key in required_keys if key not in config]
    if missing_keys:
        raise ConfigurationError(f"Missing required configuration keys: {', '.join(missing_keys)}")


@asynccontextmanager
async def get_aws_clients(timeout: int = DEFAULT_TIMEOUT):
    """Initialize and manage AWS client sessions.

    Args:
        timeout: Operation timeout in seconds

    Yields:
        Tuple of (sqs_client, dynamodb_table)
    """
    try:
        dynamodb_table = aws_service_account.get('dynamodb')
        if not dynamodb_table:
            raise ConfigurationError("No DynamoDB table configured")

        queue_url = aws_service_account.get('sqs_queue')
        if not queue_url:
            raise ConfigurationError("No SQS queue URL configured")

        # Initialize clients
        sqs = aws__boto_wrapper.sqs_instance().meta.client
        dynamodb = aws__boto_wrapper.dynamodb_instance()
        table = dynamodb.Table(dynamodb_table)

        # Validate clients and resources
        try:
            async with asyncio.timeout(timeout):
                await asyncio.gather(
                    asyncio.to_thread(lambda: table.table_status),  # Check if table is accessible
                    asyncio.to_thread(
                        sqs.get_queue_attributes, QueueUrl=queue_url, AttributeNames=['QueueArn']
                    ),  # Check if queue is accessible
                )
        except Exception as e:  # noqa BLE001
            raise ConfigurationError("Failed to validate AWS resources") from e

        yield sqs, table, queue_url
    finally:
        # Any cleanup if needed
        pass


def validate_timestamp(timestamp: str) -> None:
    """Validate timestamp format.

    Args:
        timestamp: ISO format timestamp string to validate
    """
    try:
        datetime.fromisoformat(timestamp)
    except ValueError as e:
        raise ValueError(f"Invalid timestamp format: {timestamp}") from e


def create_dynamodb_item(
    ctx: TransactionContext, function_name: str, input_parameters: Dict[str, Any]
) -> Dict[str, Any]:
    """Create DynamoDB item for job tracking.

    Args:
        ctx: Transaction context containing job metadata
        function_name: Full path to handler function
        input_parameters: Parameters for the job

    Returns:
        Dict[str, Any]: DynamoDB item ready for insertion
    """
    if not function_name or not isinstance(function_name, str):
        raise ValueError("function_name must be a non-empty string")

    if not isinstance(input_parameters, dict):
        raise ValueError("input_parameters must be a dictionary")

    # Convert ISO timestamp string to Unix timestamp (seconds since epoch)
    timestamp_dt = datetime.fromisoformat(ctx.timestamp)
    timestamp_unix = int(timestamp_dt.timestamp())
    return {
        'job_id': ctx.job_id,
        'job_app': ctx.job_app,
        'timestamp': timestamp_unix,
        'function': {'name': function_name, 'input_parameters': input_parameters},
        'status': "QUEUED",
    }


def should_retry(error: Exception, retry_count: int, max_retries: int) -> bool:
    """Determine if operation should be retried based on error type.

    Args:
        error: The exception that occurred
        retry_count: Current number of retry attempts
        max_retries: Maximum number of retries allowed

    Returns:
        bool: True if operation should be retried, False otherwise
    """
    if retry_count >= max_retries:
        return False

    if isinstance(error, ClientError):
        error_code = error.response['Error']['Code']
        return error_code in {
            'ProvisionedThroughputExceededException',
            'ThrottlingException',
            'RequestLimitExceeded',
            'InternalServerError',
            'ServiceUnavailable',
        }

    return isinstance(error, (TimeoutError, asyncio.TimeoutError))


async def _handle_dynamodb_write(
    table: Any, dynamodb_item: Dict[str, Any], ctx: TransactionContext, timeout: int
) -> None:
    """Handle DynamoDB write operation with retry logic.

    Args:
        table: DynamoDB table resource
        dynamodb_item: Item to write to DynamoDB
        ctx: Transaction context for metrics
        timeout: Operation timeout in seconds
    """
    start_time = time.time()
    async with asyncio.timeout(timeout):
        await asyncio.to_thread(
            table.put_item,
            Item=dynamodb_item,
            ConditionExpression='attribute_not_exists(job_id)',
        )
    ctx.metrics.dynamodb_latency = time.time() - start_time


async def _handle_sqs_message(
    sqs: Any,
    queue_url: str,
    message: Dict[str, Any],
    job_app: str,
    ctx: TransactionContext,
    timeout: int,
) -> None:
    """Handle SQS message sending with retry logic.

    Args:
        sqs: SQS client
        queue_url: URL of the SQS queue
        message: Message to send
        job_app: Type of app for message grouping
        ctx: Transaction context for metrics
        timeout: Operation timeout in seconds
    """
    start_time = time.time()
    async with asyncio.timeout(timeout):
        # Prepare base message parameters
        message_params = {
            'QueueUrl': queue_url,
            'MessageBody': json.dumps(message),
            'MessageAttributes': {
                'TraceId': {'StringValue': ctx.trace_id, 'DataType': 'String'},
                'JobApp': {'StringValue': job_app, 'DataType': 'String'},
            },
        }

        # Add FIFO queue parameters only if queue ends with .fifo
        if queue_url.endswith('.fifo'):
            message_params.update(
                {
                    'MessageDeduplicationId': ctx.job_id,
                    'MessageGroupId': job_app,
                }
            )

        await asyncio.to_thread(sqs.send_message, **message_params)

    ctx.metrics.sqs_latency = time.time() - start_time


async def _cleanup_dynamodb_entry(
    table: Any, ctx: TransactionContext, timeout: int, error_msg: str
) -> None:
    """Clean up DynamoDB entry in case of failure.

    Args:
        table: DynamoDB table resource
        ctx: Transaction context with job details
        timeout: Operation timeout in seconds
        error_msg: Error message for logging
    """
    try:
        async with asyncio.timeout(timeout):
            await asyncio.to_thread(
                table.delete_item,
                Key={'job_id': ctx.job_id, 'timestamp': ctx.timestamp},
                ConditionExpression='attribute_exists(job_id)',
            )
    except Exception as cleanup_error:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Failed to cleanup DynamoDB entry: {ctx.job_id}",
            extra_fields={"error": str(cleanup_error), "trace_id": ctx.trace_id},
        )
        raise CleanupError(
            f"Transaction failed and cleanup failed: {error_msg}",
            details={"cleanup_error": str(cleanup_error)},
        ) from cleanup_error

    logger.log_agnostic(
        level="INFO",
        message=f"Cleaned up DynamoDB entry for failed transaction: {ctx.job_id}",
        extra_fields={"stage": "cleanup", "trace_id": ctx.trace_id},
    )


async def queue_job_transaction(
    job_app: str,
    input_parameters: Dict[str, Any],
    function_name: str,
    message_data: Dict[str, Any],
    job_id: str = None,
    max_retries: int = 3,
    timeout: int = DEFAULT_TIMEOUT,
    parent_trace_id: str = "",
) -> Dict[str, Any]:
    """Handle job queueing transaction ensuring atomicity between DynamoDB and SQS.

    Args:
        job_app: Type of app (e.g., 'data_transformation)
        input_parameters: Parameters for the job
        function_name: Full path to handler function
        message_data: Additional data for SQS message
        job_id: Optional job identifier. If None, a new UUID will be generated
        max_retries: Maximum number of retries for transient failures
        timeout: Operation timeout in seconds
        parent_trace_id: Optional parent trace ID for request tracing

    Returns:
        Dict[str, Any]: Dictionary containing job_id and timestamp
    """
    if not job_app or not isinstance(job_app, str):
        raise ValueError("job_app must be a non-empty string")
    if job_id is None or not isinstance(job_id, str):
        job_id = str(uuid4())
    # Initialize context and prepare data
    ctx = TransactionContext(
        job_id=job_id,
        job_app=job_app,
        timestamp=datetime.now(tz.utc).isoformat(),
        metrics=TransactionMetrics(start_time=time.time()),
        parent_trace_id=parent_trace_id,
    )

    timestamp_dt = datetime.fromisoformat(ctx.timestamp)
    timestamp_unix = int(timestamp_dt.timestamp())
    message = {
        'job_id': ctx.job_id,
        'job_app': job_app,
        'timestamp': timestamp_unix,
        'trace_id': ctx.trace_id,
        'parent_trace_id': ctx.parent_trace_id,
        **message_data,
    }

    # Update request context for logging
    request_context.set(
        {
            "job_id": ctx.job_id,
            "job_app": job_app,
            "request_id": ctx.job_id,
            "parent_request_id": ctx.parent_trace_id,
            "timestamp": ctx.timestamp,
            "function": {"name": function_name, "input_parameters": input_parameters},
        }
    )

    # Get configuration and validate
    dynamodb_item = create_dynamodb_item(ctx, function_name, input_parameters)
    validate_message_size(message, dynamodb_item)

    logger.log_agnostic(
        level="INFO",
        message=f"Starting transaction for job_id: {ctx.job_id}",
        extra_fields={
            "stage": "start",
            "job_id": ctx.job_id,
            "job_app": job_app,
            "trace_id": ctx.trace_id,
            "parent_trace_id": ctx.parent_trace_id,
        },
    )

    retry_count = 0
    last_error = None

    while True:
        try:
            async with get_aws_clients(timeout) as (sqs, table, queue_url):
                # Phase 1: Write to DynamoDB
                await _handle_dynamodb_write(table, dynamodb_item, ctx, timeout)

                logger.log_agnostic(
                    level="INFO",
                    message=f"DynamoDB write successful for job_id: {ctx.job_id}",
                    extra_fields={
                        "stage": "dynamodb_write",
                        "job_id": ctx.job_id,
                        "latency": ctx.metrics.dynamodb_latency,
                        "trace_id": ctx.trace_id,
                    },
                )

                # Phase 2: Send to SQS
                await _handle_sqs_message(sqs, queue_url, message, job_app, ctx, timeout)

                # Success! Update metrics and log
                ctx.metrics.end_time = time.time()
                logger.log_agnostic(
                    level="INFO",
                    message=f"Transaction completed for job_id: {ctx.job_id}",
                    extra_fields={
                        "stage": "complete",
                        "job_id": ctx.job_id,
                        "trace_id": ctx.trace_id,
                        "metrics": {
                            "total_duration": ctx.metrics.total_duration,
                            "dynamodb_latency": ctx.metrics.dynamodb_latency,
                            "sqs_latency": ctx.metrics.sqs_latency,
                            "retries": retry_count,
                        },
                    },
                )
                break

        except (DynamoDBError, SQSError, TimeoutError) as e:
            last_error = e
            error_msg = str(e)
            retry_count += 1
            ctx.metrics.retries = retry_count

            logger.log_agnostic(
                level="ERROR",
                message=f"Transaction failed for job_id: {ctx.job_id}",
                extra_fields={
                    "error": error_msg,
                    "stage": "failed",
                    "retry_count": retry_count,
                    "trace_id": ctx.trace_id,
                    "metrics": {
                        "duration": time.time() - ctx.metrics.start_time,
                        "dynamodb_latency": ctx.metrics.dynamodb_latency,
                        "sqs_latency": ctx.metrics.sqs_latency,
                    },
                },
            )

            if not should_retry(e.__cause__ if e.__cause__ else e, retry_count, max_retries):
                # Cleanup and raise if we're not retrying
                await _cleanup_dynamodb_entry(table, ctx, timeout, error_msg)
                raise last_error from e

            # Calculate exponential backoff with jitter
            delay = min(
                MAX_RETRY_DELAY, (2**retry_count) + (secrets.SystemRandom().random() * 0.1)
            )
            await asyncio.sleep(delay)
            continue

    return {'job_id': ctx.job_id, 'timestamp': timestamp_unix}
