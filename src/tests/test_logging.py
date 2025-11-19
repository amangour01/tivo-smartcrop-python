"""
Test module for logging functionality, including S3 upload capabilities.
"""

import time
from datetime import datetime
import logging
from src.core.log import logger, S3Handler, JSONLogger


def test_logging_and_rotation():
    """
    Quick test to verify logging and S3 upload functionality.
    This test:
    1. Writes test log messages
    2. Forces a log rotation
    3. Verifies the upload to S3
    """
    # Initialize logger with testing flag
    test_logger = JSONLogger(testing=True)

    # Log some test messages
    test_logger.log_agnostic(level="INFO", message="=== Starting Quick Logging Test ===")
    test_logger.log_agnostic(level="INFO", message="Test log message 1")
    test_logger.log_agnostic(level="ERROR", message="Test error message")
    test_logger.log_agnostic(
        level="INFO",
        message="Test message with extra fields",
        extra_fields={"field1": "value1", "field2": "value2"},
    )

    # Get the S3Handler instance
    s3_handler = None
    for handler in test_logger.json_logger.handlers:
        if isinstance(handler, S3Handler):
            s3_handler = handler
            break

    if s3_handler:
        test_logger.log_agnostic(level="INFO", message="Found S3Handler, forcing log rotation...")
        # Force a rollover
        s3_handler.doRollover()

        # Log more messages to new file
        test_logger.log_agnostic(
            level="INFO",
            message="Test log message after rotation",
            extra_fields={"rotation_test": True},
        )

        test_logger.log_agnostic(level="INFO", message="Test completed. Please verify:")
        test_logger.log_agnostic(
            level="INFO", message="1. Check local 'logs' directory for rotated files"
        )
        test_logger.log_agnostic(level="INFO", message="2. Check S3 bucket for uploaded log file")
        test_logger.log_agnostic(level="INFO", message=f"3. S3 URI: {s3_handler.s3_uri}")
    else:
        test_logger.log_agnostic(
            level="WARNING", message="No S3Handler found in logger configuration!"
        )


def test_daily_rotation():
    """
    Test to simulate daily rotation behavior.
    For testing purposes, this runs for 2 minutes with logs every 10 seconds.
    """
    logging.info("=== Starting Daily Rotation Test ===")
    start_time = datetime.now()

    logging.info(f"Test started at: {start_time}")
    logging.info("Will log messages every 10 seconds for 2 minutes...")

    try:
        for i in range(12):  # 2 minutes worth of logs
            logger.log_agnostic(
                level="INFO",
                message=f"Test log {i} at {datetime.now().isoformat()}",
                extra_fields={"iteration": i, "test_type": "daily_rotation"},
            )
            if i < 11:  # Don't sleep after the last iteration
                time.sleep(10)

        logging.info("Test completed. Please check:")
        logging.info("1. Local logs directory for files")
        logging.info("2. S3 bucket for uploaded files")

    except KeyboardInterrupt:
        logging.warning("Test interrupted by user")
    except Exception as e:  # noqa BLE001
        logging.error(f"Test failed with error: {e}")


def test_error_handling():
    """
    Test error handling capabilities of the logging system.
    Tests various error scenarios like invalid URIs and file paths.
    """
    logging.info("=== Starting Error Handling Test ===")

    # Test with invalid S3 URI
    logging.info("Testing invalid S3 URI...")
    try:
        handler = S3Handler(filename="test.log", s3_uri="invalid-uri", when='D', interval=1)
        handler.doRollover()
    except Exception as e:  # noqa BLE001
        logging.info(f"Expected error for invalid URI: {e}")

    # Test with non-existent local file
    logging.info("Testing non-existent file path...")
    try:
        handler = S3Handler(
            filename="nonexistent/path/test.log",
            s3_uri="s3://valid-bucket/logs/",
            when='D',
            interval=1,
        )
        handler.doRollover()
    except Exception as e:  # noqa BLE001
        logging.info(f"Expected error for invalid file: {e}")


if __name__ == "__main__":
    # Run all tests
    logging.info("Running logging system tests...")

    try:
        # Quick test
        test_logging_and_rotation()

        # Error handling test
        test_error_handling()

        # Daily rotation test (runs for 2 minutes)
        test_daily_rotation()

    except KeyboardInterrupt:
        logging.warning("Tests interrupted by user")
    except Exception as e:  # noqa BLE001
        logging.error(f"Tests failed with error: {e}")
    finally:
        logging.info("Tests completed. Please check logs directory and S3 bucket for results.")
