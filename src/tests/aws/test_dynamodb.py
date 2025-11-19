"""Test cases for DynamoDB operations."""

import pytest
from typing import List, Dict, Any
from datetime import datetime, timezone
from contextlib import suppress
from src.cloud_services.aws.aws_wrapper import aws__boto_wrapper

# Constants
TEST_TABLE = "dev--xperi--transformers"  # Using the first table from config
INVALID_TABLE = "non-existent-table"
TEST_ITEMS_COUNT = 5


def get_table_info() -> Dict[str, Any]:
    """Get table information including partition key and its type.

    Returns:
        Dict[str, Any]: Dictionary containing:
            - partition_key (str): Name of the table's partition key
            - key_type (str): Type of the partition key (e.g., 'S' for string, 'N' for number)
    """
    dynamodb = aws__boto_wrapper.dynamodb_instance()
    table = dynamodb.Table(TEST_TABLE)
    table_description = table.meta.client.describe_table(TableName=TEST_TABLE)

    key_schema = table_description['Table']['KeySchema']
    partition_key = next(
        (key['AttributeName'] for key in key_schema if key['KeyType'] == 'HASH'), None
    )

    # Get attribute type for partition key
    attribute_definitions = table_description['Table']['AttributeDefinitions']
    partition_key_type = next(
        (
            attr['AttributeType']
            for attr in attribute_definitions
            if attr['AttributeName'] == partition_key
        ),
        None,
    )

    return {'partition_key': partition_key, 'key_type': partition_key_type}


def generate_test_items(partition_key: str, key_type: str) -> List[str]:
    """Generate test items based on partition key type.

    Args:
        partition_key (str): Name of the partition key in the table
        key_type (str): Type of the partition key ('S' for string, 'N' for number)

    Returns:
        List[str]: List of generated test item values matching the key type

    Raises:
        ValueError: If key_type is not supported
    """
    items = []
    timestamp = int(datetime.now(timezone.utc).timestamp())

    for i in range(TEST_ITEMS_COUNT):
        if key_type == 'S':  # String
            items.append(f"test_item_{timestamp}_{i}")
        elif key_type == 'N':  # Number
            items.append(str(timestamp + i))
        else:
            raise ValueError(f"Unsupported key type: {key_type}")

    return items


def add_test_items(items: List[str], partition_key: str) -> None:
    """Add test items to the table.

    Args:
        items (List[str]): List of values to use as partition keys for test items
        partition_key (str): Name of the partition key in the table
    """
    dynamodb = aws__boto_wrapper.dynamodb_instance()
    table = dynamodb.Table(TEST_TABLE)

    with table.batch_writer() as batch:
        for item in items:
            batch.put_item(
                Item={
                    partition_key: item,
                    'test_data': 'test_value',
                    'timestamp': int(datetime.now(timezone.utc).timestamp()),
                }
            )


@pytest.fixture
def test_items():
    """Fixture to create and clean up test items."""
    table_info = get_table_info()
    items = generate_test_items(table_info['partition_key'], table_info['key_type'])

    # Add test items
    add_test_items(items, table_info['partition_key'])

    yield items, table_info

    # Cleanup: Delete any remaining items
    with suppress(Exception):
        aws__boto_wrapper.delete_dynamodb_items(TEST_TABLE, table_info['partition_key'], items)


def test_successful_deletion(test_items):
    """Test successful deletion of items.

    Args:
        test_items (Tuple[List[str], Dict[str, Any]]): Fixture containing:
            - List of test item values
            - Dictionary with table information
    """
    items, table_info = test_items

    result = aws__boto_wrapper.delete_dynamodb_items(
        TEST_TABLE, table_info['partition_key'], items
    )

    assert len(result['successful']) == TEST_ITEMS_COUNT  # noqa: S101
    assert len(result['failed']) == 0  # noqa: S101

    # Verify items are actually deleted
    dynamodb = aws__boto_wrapper.dynamodb_instance()
    table = dynamodb.Table(TEST_TABLE)

    for item in items:
        response = table.get_item(Key={table_info['partition_key']: item})
        assert 'Item' not in response  # noqa: S101


def test_delete_nonexistent_items():
    """Test deletion of non-existent items."""
    table_info = get_table_info()
    fake_items = ["ABC", "DEF", "GHI"]

    result = aws__boto_wrapper.delete_dynamodb_items(
        TEST_TABLE, table_info['partition_key'], fake_items
    )

    assert len(result['successful']) == 0  # noqa: S101
    assert len(result['failed']) == 3  # noqa: S101
    for failed in result['failed']:
        assert 'Item does not exist' in failed['error']  # noqa: S101


def test_delete_from_nonexistent_table():
    """Test deletion from a non-existent table."""
    with pytest.raises(ValueError) as exc_info:
        aws__boto_wrapper.delete_dynamodb_items(INVALID_TABLE, "some_key", ["value1"])

    assert str(exc_info.value) == f"Table '{INVALID_TABLE}' does not exist"  # noqa: S101


def test_delete_with_wrong_partition_key(test_items):
    """Test deletion with incorrect partition key name.

    Args:
        test_items (Tuple[List[str], Dict[str, Any]]): Fixture containing:
            - List of test item values
            - Dictionary with table information
    """
    items, table_info = test_items
    wrong_key = "wrong_partition_key"

    with pytest.raises(ValueError) as exc_info:
        aws__boto_wrapper.delete_dynamodb_items(TEST_TABLE, wrong_key, items)

    assert "does not match table's partition key" in str(exc_info.value)  # noqa: S101


def test_delete_with_empty_values():
    """Test deletion with empty values list."""
    table_info = get_table_info()

    with pytest.raises(ValueError) as exc_info:
        aws__boto_wrapper.delete_dynamodb_items(TEST_TABLE, table_info['partition_key'], [])

    assert str(exc_info.value) == "No values provided for deletion"  # noqa: S101


def test_delete_with_invalid_table_name():
    """Test deletion with invalid table name."""
    with pytest.raises(ValueError) as exc_info:
        aws__boto_wrapper.delete_dynamodb_items("", "some_key", ["value1"])  # Empty table name

    assert str(exc_info.value) == "Invalid table name provided"  # noqa: S101


def test_partial_deletion(test_items):
    """Test partial deletion where some items exist and others don't.

    Args:
        test_items (Tuple[List[str], Dict[str, Any]]): Fixture containing:
            - List of test item values
            - Dictionary with table information
    """
    items, table_info = test_items

    # Add some non-existent items to the list
    mixed_items = items[:2] + ["nonexistent1", "nonexistent2"]

    result = aws__boto_wrapper.delete_dynamodb_items(
        TEST_TABLE, table_info['partition_key'], mixed_items
    )

    assert len(result['successful']) == 2  # noqa S101
    assert len(result['failed']) == 2  # noqa S101

    # Verify successful deletions
    dynamodb = aws__boto_wrapper.dynamodb_instance()
    table = dynamodb.Table(TEST_TABLE)

    for item in items[:2]:
        response = table.get_item(Key={table_info['partition_key']: item})
        assert 'Item' not in response  # noqa S101

    # Verify failed deletions have correct error message
    for failed in result['failed']:
        assert 'Item does not exist' in failed['error']  # noqa S101
