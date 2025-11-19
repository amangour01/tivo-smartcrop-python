"""
This module defines custom exceptions for the preprocessing engine.
"""


class AppBaseError(Exception):
    """Base exception for all application-specific exceptions."""

    def __init__(self, message=None, details=None):
        """
        Initialize base error.

        Args:
            message (str, optional): Error message for the exception. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        self.message = message or "An application error occurred"
        self.details = details or {}
        super().__init__(self.message)


class OperationalError(AppBaseError):
    """Base class for operational errors (expected errors during normal operation)."""

    def __init__(self, message=None, details=None):
        """
        Initialize operational error.

        Args:
            message (str, optional): Error message for the operation. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "An operational error occurred", details)


class ProgrammingError(AppBaseError):
    """Base class for programming errors (unexpected errors, likely bugs)."""

    def __init__(self, message=None, details=None):
        """
        Initialize programming error.

        Args:
            message (str, optional): Error message for programming issue. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "An unexpected programming error occurred", details)


class DataProcessingError(OperationalError):
    """Raised when data processing fails."""

    def __init__(self, message=None, details=None):
        """
        Initialize data processing error.

        Args:
            message (str, optional): Error message for data processing issue. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "Failed to process data", details)


class ValidationError(OperationalError):
    """Raised when data validation fails."""

    def __init__(self, message=None, details=None):
        """
        Initialize validation error.

        Args:
            message (str, optional): Error message for validation failure. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "Data validation failed", details)


class ConfigurationError(ProgrammingError):
    """Raised when there's a configuration error."""

    def __init__(self, message=None, details=None):
        """
        Initialize configuration error.

        Args:
            message (str, optional): Error message for config issue. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "Invalid configuration", details)


class DatabaseConnectionError(OperationalError):
    """Raised when database connection fails."""

    def __init__(self, message=None, details=None):
        """
        Initialize database connection error.

        Args:
            message (str, optional): Error message for database connection issue. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "Failed to connect to database", details)


class FileProcessingError(OperationalError):
    """Raised when file processing fails."""

    def __init__(self, message=None, details=None):
        """
        Initialize file error.

        Args:
            message (str, optional): Error message for file operation. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "Failed to process file", details)


class XMLProcessingError(DataProcessingError):
    """Raised when XML processing fails."""

    def __init__(self, message=None, details=None):
        """
        Initialize XML processing error.

        Args:
            message (str, optional): Error message for XML processing issue. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "Failed to process XML data", details)


class QueueError(AppBaseError):
    """Raised when SQS operations fail."""

    pass


class TransactionError(AppBaseError):
    """Raised when transaction operations fail."""

    pass
