"""
This module provides utility functions for common DynamoDB operations.
It centralizes DynamoDB operations that are used across different applications.
"""

from typing import Dict, List, Any, Union
from src.cloud_services.aws.aws_wrapper import aws__boto_wrapper
from fastapi.responses import JSONResponse
from src.core.log import logger


class DynamoDBOperations:
    """Utility class for common DynamoDB operations."""

    def __init__(self):
        """Initialize DynamoDBOperations with AWS wrapper instance."""
        self.aws_wrapper = aws__boto_wrapper

    def delete_items(
        self, table_name: str, partition_key: str, values: List[str], response_format: str = "api"
    ) -> Union[Dict[str, Any], JSONResponse]:
        """
        Delete multiple items from a DynamoDB table based on partition key values.
        This is a common utility function that can be used by any application.

        Args:
            table_name (str): Name of the DynamoDB table
            partition_key (str): Name of the partition key
            values (List[str]): List of partition key values to delete
            response_format (str, optional): Format of the response.
                                          'api' for JSONResponse format,
                                          'raw' for raw dictionary.
                                          Defaults to 'api'.

        Returns:
            Union[Dict[str, Any], JSONResponse]: Response containing success/failure status
            If response_format is 'api':
                JSONResponse with status and data
            If response_format is 'raw':
                {
                    'successful': List[str],  # List of successfully deleted values
                    'failed': List[Dict[str, str]]  # List of failed values with error messages
                }

        Raises:
            ValueError: If input parameters are invalid
        """
        try:
            # Log the deletion attempt
            logger.log_agnostic(
                "INFO",
                f"Attempting to delete {len(values)} items from table '{table_name}' "
                f"using partition key '{partition_key}'",
            )

            # Perform the deletion
            result = self.aws_wrapper.delete_dynamodb_items(
                table_name=table_name, partition_key=partition_key, values=values
            )

            # Log the results
            logger.log_agnostic(
                "INFO",
                f"Deletion complete. Successfully deleted: {len(result['successful'])} items. "
                f"Failed: {len(result['failed'])} items.",
            )

            if response_format == "raw":
                return result

            # Return JSONResponse based on the result
            if not result['failed']:
                return JSONResponse(
                    content={
                        "status": "success",
                        "message": "All items deleted successfully",
                        "data": result,
                    }
                )

            if not result['successful']:
                return JSONResponse(
                    content={
                        "status": "error",
                        "message": "Failed to delete all items",
                        "error": {"type": "deletion_error", "details": result},
                    }
                )

            return JSONResponse(
                content={
                    "status": "partial_success",
                    "message": "Some items were deleted successfully",
                    "data": result,
                }
            )

        except ValueError as ve:
            error_msg = str(ve)
            logger.log_agnostic(
                "ERROR",
                f"Validation error in delete_items: {error_msg}",
            )
            return (
                JSONResponse(
                    content={
                        "status": "error",
                        "message": error_msg,
                        "error": {"type": "validation_error", "details": str(ve)},
                    },
                    status_code=400,
                )
                if response_format == "api"
                else {"successful": [], "failed": [{"value": "validation", "error": error_msg}]}
            )

        except Exception as e:  # noqa BLE001
            error_msg = f"Unexpected error in delete_items: {str(e)}"
            logger.log_agnostic(
                "ERROR",
                error_msg,
                exc_info=True,
            )
            return (
                JSONResponse(
                    content={
                        "status": "error",
                        "message": error_msg,
                        "error": {"type": "unexpected_error", "details": str(e)},
                    },
                    status_code=500,
                )
                if response_format == "api"
                else {"successful": [], "failed": [{"value": "unexpected", "error": error_msg}]}
            )


# Create a singleton instance
dynamodb_ops = DynamoDBOperations()
