"""Test configuration and fixtures."""

import os
import sys
import pytest
from unittest.mock import MagicMock, patch


# Add src to PYTHONPATH
src_path = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if src_path not in sys.path:
    sys.path.append(src_path)


def pytest_configure(config):
    """Configure pytest.

    Args:
        config: The pytest config object used to add custom markers and configurations.
    """
    # Set timezone to UTC for all tests
    os.environ['TZ'] = 'UTC'

    # Add markers
    config.addinivalue_line("markers", "asyncio: mark test as an async test")


@pytest.fixture
def mock_aws_config():
    """Mock AWS configuration.

    Returns:
        dict: Mock AWS configuration dictionary.
    """
    return {
        'AWS_REGION': 'us-east-1',
        'DYNAMODB_TABLE': 'test-table',
        'SQS_QUEUE': 'test-queue',
        'AWS_ACCESS_KEY_ID': 'test-key',
        'AWS_SECRET_ACCESS_KEY': 'test-secret',
    }


@pytest.fixture
def mock_aws_session():
    """Mock AWS session."""
    with patch('boto3.Session') as mock_session:
        yield mock_session


@pytest.fixture
def mock_dynamodb_table():
    """Mock DynamoDB table.

    Returns:
        MagicMock: Mock DynamoDB table object.
    """
    table = MagicMock()
    table.name = 'test-table'
    return table


@pytest.fixture
def mock_sqs_client():
    """Mock SQS client.

    Returns:
        MagicMock: Mock SQS client object.
    """
    client = MagicMock()
    client.get_queue_url.return_value = {'QueueUrl': 'https://test-queue-url'}
    return client
