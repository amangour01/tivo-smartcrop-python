"""Tests for the transaction module."""

from datetime import datetime, timezone
import asyncio
from unittest import mock
from contextlib import asynccontextmanager
import pytest
from botocore.exceptions import ClientError
import time
import os

from src.utils.transaction import queue_job_transaction, TransactionContext, TransactionMetrics

pytestmark = pytest.mark.asyncio


@pytest.fixture(autouse=True)
def mock_dependencies():
    """Mock global dependencies.

    Returns:
        tuple: A tuple containing mock objects for settings, boto, context, and logger.
    """
    # Set test environment variables
    os.environ["DEPLOYMENT_CONFIG__ENVIRONMENT"] = "test"

    with (
        mock.patch('src.utils.transaction.app_settings') as mock_settings,
        mock.patch('src.utils.transaction.aws__boto_wrapper') as mock_boto,
        mock.patch('src.utils.transaction.request_context') as mock_context,
        mock.patch('src.utils.transaction.logger') as mock_logger,
        mock.patch('src.utils.transaction.secrets.SystemRandom') as mock_random,
        mock.patch('src.utils.transaction.create_dynamodb_item') as mock_create_item,
    ):
        # Configure app settings
        mock_settings.get.side_effect = lambda key, default=None: {
            'aws_config': {
                'service_accounts': [
                    {
                        'account_id': 'test-account',
                        'test': {'dynamodb': ['test-table'], 'sqs_queue': 'test-queue'},
                    }
                ]
            },
        }.get(key, default)

        # Configure boto wrapper
        mock_boto.account_id = 'test-account'
        mock_boto.sqs_instance.return_value.meta.client = mock.MagicMock()
        mock_boto.dynamodb_instance.return_value.Table.return_value = mock.MagicMock()

        # Configure request context
        mock_context.get_request_id.return_value = 'test-request-id'
        mock_context.get_trace_id.return_value = 'test-trace-id'
        mock_context.set = mock.MagicMock()

        # Configure logger
        mock_logger.info = mock.MagicMock()
        mock_logger.error = mock.MagicMock()
        mock_logger.debug = mock.MagicMock()
        mock_logger.log_agnostic = mock.MagicMock()

        # Configure random
        mock_random_instance = mock.MagicMock()
        mock_random_instance.random.return_value = 0.1
        mock_random.return_value = mock_random_instance

        # Configure create_dynamodb_item
        def mock_create_item_impl(ctx, function_name, input_parameters):
            """Create a mock DynamoDB item for testing.

            Args:
                ctx: The transaction context.
                function_name: The name of the function being called.
                input_parameters: The input parameters for the function.

            Returns:
                dict: A mock DynamoDB item with job details.
            """
            return {
                'job_id': ctx.job_id,
                'job_type': ctx.job_type,
                'function_name': function_name,
                'input_parameters': input_parameters,
                'timestamp': ctx.timestamp,
                'trace_id': ctx.trace_id,
                'parent_trace_id': ctx.parent_trace_id,
            }

        mock_create_item.side_effect = mock_create_item_impl

        yield mock_settings, mock_boto, mock_context, mock_logger


@pytest.fixture
def mock_aws_clients():
    """Mock AWS clients for testing."""
    mock_table = mock.MagicMock()
    mock_sqs = mock.MagicMock()
    queue_url = 'https://test-queue-url'

    @asynccontextmanager
    async def mock_get_clients(*args, **kwargs):
        """Mock context manager for getting AWS clients.

        Args:
            args: Variable positional arguments.
            kwargs: Variable keyword arguments.

        Yields:
            tuple: A tuple containing mock SQS client, mock DynamoDB table, and queue URL.
        """
        yield mock_sqs, mock_table, queue_url

    with mock.patch('src.utils.transaction.get_aws_clients', new=mock_get_clients):
        yield mock_table, mock_sqs, queue_url


@pytest.fixture
def transaction_context():
    """Create a transaction context for testing.

    Returns:
        TransactionContext: A test transaction context with predefined values.
    """
    return TransactionContext(
        job_id='test-job-id',
        job_type='test-type',
        timestamp=datetime.now(timezone.utc).isoformat(),
        metrics=TransactionMetrics(start_time=time.time()),
    )


def _verify_result_structure(result: dict) -> None:
    """Verify the structure of the transaction result.

    Args:
        result: The transaction result dictionary to verify.
    """
    if not isinstance(result, dict):
        pytest.fail("Result should be a dictionary")
    if 'job_id' not in result:
        pytest.fail("Result missing job_id")
    if 'timestamp' not in result:
        pytest.fail("Result missing timestamp")


def _verify_dynamodb_write(
    mock_table, put_item_args: dict, job_type: str, function_name: str
) -> None:
    """Verify DynamoDB write operation.

    Args:
        mock_table: The mock DynamoDB table object.
        put_item_args: The arguments passed to put_item operation.
        job_type: Expected job type.
        function_name: Expected function name.
    """
    mock_table.put_item.assert_called_once()
    if put_item_args['job_type'] != job_type:
        pytest.fail("Job type mismatch")
    if put_item_args['function_name'] != function_name:
        pytest.fail("Function name mismatch")


def _verify_sqs_message(message_args: dict, job_type: str) -> None:
    """Verify SQS message structure.

    Args:
        message_args: The arguments passed to send_message operation.
        job_type: Expected job type.
    """
    if 'MessageBody' not in message_args:
        pytest.fail("MessageBody missing")
    if 'MessageAttributes' not in message_args:
        pytest.fail("MessageAttributes missing")
    if 'JobType' not in message_args['MessageAttributes']:
        pytest.fail("JobType missing")
    if message_args['MessageAttributes']['JobType']['StringValue'] != job_type:
        pytest.fail("JobType mismatch")
    if message_args['MessageAttributes']['JobType']['DataType'] != 'String':
        pytest.fail("JobType data type mismatch")


async def test_queue_job_transaction(mock_aws_clients):
    """Test successful job transaction.

    Args:
        mock_aws_clients: Fixture providing mock AWS clients.
    """
    mock_table, mock_sqs, _ = mock_aws_clients

    # Configure mocks for success
    mock_table.put_item.return_value = {'ResponseMetadata': {'HTTPStatusCode': 200}}
    mock_sqs.get_queue_url.return_value = {'QueueUrl': 'test-queue-url'}
    mock_sqs.send_message.return_value = {'MessageId': 'test-message-id'}

    # Test data
    job_type = 'test_job'
    input_parameters = {'param1': 'value1'}
    function_name = 'test.function'
    message_data = {'data': 'test'}

    # Execute transaction
    result = await queue_job_transaction(
        job_type=job_type,
        input_parameters=input_parameters,
        function_name=function_name,
        message_data=message_data,
    )

    # Verify results
    _verify_result_structure(result)
    item_args = mock_table.put_item.call_args[1]['Item']
    _verify_dynamodb_write(mock_table, item_args, job_type, function_name)
    mock_sqs.send_message.assert_called_once()
    _verify_sqs_message(mock_sqs.send_message.call_args[1], job_type)


async def test_dynamodb_failure(mock_aws_clients):
    """Test handling of DynamoDB failures.

    Args:
        mock_aws_clients: Fixture providing mock AWS clients.
    """
    mock_table, mock_sqs, _ = mock_aws_clients

    # Simulate DynamoDB failure with a non-retryable error
    mock_table.put_item.side_effect = ClientError(
        error_response={'Error': {'Code': 'ValidationException'}}, operation_name='PutItem'
    )

    # Test that the correct error is raised
    with pytest.raises(ClientError) as exc_info:
        await queue_job_transaction(
            job_type='test_job',
            input_parameters={},
            function_name='test.function',
            message_data={},
        )

    if exc_info.value.response['Error']['Code'] != 'ValidationException':
        pytest.fail("Expected ValidationException")

    # Verify DynamoDB write was attempted
    mock_table.put_item.assert_called_once()

    # Verify SQS send was not attempted since DynamoDB write failed
    mock_sqs.send_message.assert_not_called()


@mock.patch('src.utils.transaction.get_aws_clients')
async def test_sqs_failure_with_cleanup(mock_get_aws_clients, mock_aws_clients):
    """Test cleanup on SQS failure.

    Args:
        mock_get_aws_clients: Mock for the get_aws_clients function.
        mock_aws_clients: Fixture providing mock AWS clients.
    """
    mock_table, mock_sqs, _ = mock_aws_clients

    # Configure DynamoDB success but SQS failure
    mock_table.put_item.return_value = {'ResponseMetadata': {'HTTPStatusCode': 200}}
    mock_sqs.send_message.side_effect = ClientError(
        error_response={
            'Error': {
                'Code': 'InvalidMessageContents',
                'Message': 'The message contains invalid characters',
            }
        },
        operation_name='SendMessage',
    )

    # Mock the context manager to return our mocked clients
    @asynccontextmanager
    async def mock_clients(*args, **kwargs):
        """Mock context manager for AWS clients.

        Args:
            args: Variable positional arguments.
            kwargs: Variable keyword arguments.

        Yields:
            tuple: A tuple containing mock SQS client, mock DynamoDB table, and queue URL.
        """
        yield mock_sqs, mock_table, 'https://sqs.queue.url'

    mock_get_aws_clients.return_value = mock_clients()

    # Ensure cleanup is called on SQS failure
    with pytest.raises(ClientError) as exc_info:
        await queue_job_transaction(
            job_type='test_job',
            input_parameters={},
            function_name='test.function',
            message_data={},
        )

    if exc_info.value.response['Error']['Code'] != 'InvalidMessageContents':
        pytest.fail("Expected InvalidMessageContents")

    # Verify cleanup was called
    mock_table.delete_item.assert_called_once()


async def test_retry_behavior(mock_aws_clients):
    """Test retry logic for transient failures.

    Args:
        mock_aws_clients: Fixture providing mock AWS clients.
    """
    mock_table, mock_sqs, _ = mock_aws_clients

    # Configure transient failure then success
    mock_table.put_item.side_effect = [
        ClientError(
            error_response={'Error': {'Code': 'ProvisionedThroughputExceededException'}},
            operation_name='PutItem',
        ),
        {'ResponseMetadata': {'HTTPStatusCode': 200}},
    ]
    mock_sqs.send_message.return_value = {'MessageId': 'test-message-id'}

    # Execute transaction
    result = await queue_job_transaction(
        job_type='test_job',
        input_parameters={},
        function_name='test.function',
        message_data={},
        max_retries=2,
    )

    # Verify retry occurred and eventually succeeded
    if mock_table.put_item.call_count != 2:
        pytest.fail("Expected 2 calls to put_item")
    if not isinstance(result, dict):
        pytest.fail("Result should be a dictionary")
    if 'job_id' not in result:
        pytest.fail("Result missing job_id")
    if 'timestamp' not in result:
        pytest.fail("Result missing timestamp")


def _configure_mock_delays(mock_table, mock_sqs):
    """Configure mocks with simulated network delays.

    Args:
        mock_table: The mock DynamoDB table object.
        mock_sqs: The mock SQS client object.

    Returns:
        None
    """

    async def delayed_put_item(*args, **kwargs):
        """Simulate delayed DynamoDB put_item operation.

        Args:
            args: Variable positional arguments.
            kwargs: Variable keyword arguments.

        Returns:
            dict: Mock response with HTTP status code.
        """
        await asyncio.sleep(0.1)  # Simulate network delay
        return {'ResponseMetadata': {'HTTPStatusCode': 200}}

    async def delayed_send_message(*args, **kwargs):
        """Simulate delayed SQS send_message operation.

        Args:
            args: Variable positional arguments.
            kwargs: Variable keyword arguments.

        Returns:
            dict: Mock response with message ID.
        """
        await asyncio.sleep(0.1)  # Simulate network delay
        return {'MessageId': 'test-message-id'}

    mock_table.put_item.side_effect = delayed_put_item
    mock_sqs.send_message.side_effect = delayed_send_message


def _get_metrics_log(logger_calls):
    """Extract and validate metrics log from logger calls.

    Args:
        logger_calls: List of logger call records.

    Returns:
        dict: The metrics log entry with stage='complete'.
    """
    metrics_log = next(
        (call for call in logger_calls if call['extra_fields'].get('stage') == 'complete'), None
    )
    if metrics_log is None:
        pytest.fail("No metrics log found with stage='complete'")
    return metrics_log


def _verify_metrics_values(metrics):
    """Verify metric values are within expected ranges.

    Args:
        metrics: Dictionary containing transaction metrics.
    """
    if metrics['total_duration'] <= 0:
        pytest.fail("total_duration should be greater than 0")
    if metrics['dynamodb_latency'] <= 0:
        pytest.fail("dynamodb_latency should be greater than 0")
    if metrics['sqs_latency'] <= 0:
        pytest.fail("sqs_latency should be greater than 0")
    if metrics['retries'] != 0:
        pytest.fail(f"Expected 0 retries, got {metrics['retries']}")


async def test_metrics_tracking(mock_logger, mock_aws_clients):
    """Test transaction metrics tracking.

    Args:
        mock_logger: Mock logger object.
        mock_aws_clients: Fixture providing mock AWS clients.
    """
    mock_table, mock_sqs, _ = mock_aws_clients

    # Configure mocks with delays
    _configure_mock_delays(mock_table, mock_sqs)

    # Execute transaction
    result = await queue_job_transaction(
        job_type='test_job', input_parameters={}, function_name='test.function', message_data={}
    )

    # Verify result structure
    _verify_result_structure(result)

    # Verify metrics were logged and validate values
    logger_calls = [call.kwargs for call in mock_logger.log_agnostic.call_args_list]
    metrics_log = _get_metrics_log(logger_calls)
    _verify_metrics_values(metrics_log['extra_fields']['metrics'])
