"""
This module provides utility functions for the application.
It includes functions for converting tracebacks to dictionaries,
generating UUIDs, and determining file types.
"""

import ast
import hashlib
import os
import sys
import uuid
from uuid import UUID
from pathlib import Path
from typing import Union, Dict, List, Any
import pandas as pd
from docstring_parser import parse, DocstringStyle
import magic
import json
from src.core.log import logger
from src.common.exceptions import OperationalError, ValidationError
from src.common.common import type_check
from src.common.traceback_utils import traceback_to_dict
from decimal import Decimal
from src.settings.config import app_settings
import datetime


@type_check(file_path=str)
def generate_file_checksum(file_path: str) -> str:
    """
    Generate the SHA-256 checksum of a file.

    This function reads a file in chunks and computes its SHA-256 checksum.
    This is useful for verifying the integrity of files.

    Args:
        file_path (str): The path to the file for which the checksum is to be generated.

    Returns:
        str: A string representing the hexadecimal SHA-256 checksum of the file.

    Example:
    >>> checksum = generate_file_checksum('/path/to/file.txt')
    >>> print(checksum)
    """

    sha256_hash = hashlib.sha256()

    # Read the file in chunks to handle large files
    with open(file_path, 'rb') as f:
        # Read the file in 4096 byte chunks
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)

    # Return the hexadecimal representation of the checksum
    return sha256_hash.hexdigest()


@type_check(file_path=str)
def get_file_type(file_path: str) -> str | None:
    """
    Determine the file type based on its content.

    Args:
        file_path (str): Path to the file to be checked.

    Returns:
        str | None: A string representing the file type.
    """
    try:
        # Create a magic object
        mime = magic.Magic(mime=True)
        # Get the MIME type of the file
        file_type = mime.from_file(file_path)
        return file_type
    except (OSError, IOError) as e:
        traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
        logger.log_agnostic(level="ERROR", message=traceback_json)
        raise OperationalError(
            "Error determining file type",
            details={"error": str(e), "file_path": file_path},
        ) from e
    except Exception as e:  # noqa: BLE001
        traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
        logger.log_agnostic(level="ERROR", message=traceback_json)
        raise OperationalError(
            "Unexpected error determining file type",
            details={"error": str(e), "file_path": file_path},
        ) from e


@type_check(errors=dict)
def categorize_errors(errors: dict):
    """
    Categorizes validation errors from XML validation process.
    Takes an error dictionary and returns a formatted error response.

    Args:
        errors: Dictionary containing validation errors

    Returns:
        Dictionary with categorized errors
    """
    error_response = {
        'Errors': errors['Errors'],
    }
    return error_response


@type_check(current_dt=pd.Timestamp, next_dt=pd.Timestamp | None)
def calculate_duration(current_dt: pd.Timestamp, next_dt: pd.Timestamp | None) -> str:
    """
    Calculates the duration between two datetime objects in minutes.
    Used for determining program lengths in a schedule.

    Args:
        current_dt (pandas.Timestamp): Current program's datetime
        next_dt (pandas.Timestamp | None): Next program's datetime (can be None for last program)

    Returns:
        str: Duration in minutes as a string
    """
    if next_dt is None:
        return "60"  # Default duration for the last program

    # Calculate duration in minutes
    duration_minutes = (next_dt - current_dt).total_seconds() / 60

    # Handle overnight programs (negative duration)
    if duration_minutes < 0:
        duration_minutes += 1440  # Add 24 hours in minutes

    return str(int(duration_minutes))


@type_check(input_string=str)
def generate_uuid(input_string: str) -> str:
    """
    Given a string, create a UUID string that will always be the same for that string.

    Args:
        input_string (str): The input string to generate a UUID for.

    Returns:
        str: The UUID string.
    """
    # Generate the SHA-256 hash of the input string
    sha256_hash = hashlib.sha256(input_string.encode()).hexdigest()
    # Use the first 32 characters of the hash to create a UUID
    uuid_string = str(uuid.UUID(sha256_hash[:32], version=4))
    return uuid_string


def convert_dynamodb_item(item: Union[Dict, List, Any]) -> Union[Dict, List, Any]:
    """Convert DynamoDB item to JSON-serializable format.

    Recursively converts all Decimal types to float/int and handles
    other DynamoDB-specific types to ensure JSON serializability.

    Args:
        item: DynamoDB item or list of items to convert

    Returns:
        Converted item with JSON-serializable types
    """
    if isinstance(item, dict):
        return {k: convert_dynamodb_item(v) for k, v in item.items()}
    elif isinstance(item, list):
        return [convert_dynamodb_item(i) for i in item]
    elif isinstance(item, set):
        return [convert_dynamodb_item(i) for i in item]  # Convert set to list
    elif isinstance(item, Decimal):
        # Convert Decimal to int if it has no decimal places
        return int(item) if item % 1 == 0 else float(item)
    else:
        return item


def _check_function_params(node, parsed):
    """Check function parameter documentation.

    Args:
        node: AST node of the function
        parsed: Parsed docstring object

    Returns:
        list: List of documentation issues found
    """
    issues = []

    func_args = {arg.arg for arg in node.args.args if arg.arg != 'self'}
    if node.args.vararg:  # Add *args if present
        func_args.add(node.args.vararg.arg)
    if node.args.kwarg:  # Add **kwargs if present
        func_args.add(node.args.kwarg.arg)

    docstring_args = {param.arg_name for param in parsed.params}

    # Check for missing parameter documentation
    missing_args = func_args - docstring_args
    if missing_args:
        issues.append(f"missing parameter documentation for: {', '.join(missing_args)}")

    # Check for extra parameter documentation
    extra_args = docstring_args - func_args
    if extra_args:
        issues.append(f"documented non-existent parameters: {', '.join(extra_args)}")

    # Check return value documentation if function has return statement
    has_return = any(isinstance(n, ast.Return) and n.value is not None for n in ast.walk(node))
    has_return_doc = parsed.returns is not None
    if has_return and not has_return_doc and not isinstance(node, ast.AsyncFunctionDef):
        issues.append("missing return value documentation")

    return issues


def _parse_docstring(node):
    """Parse and validate docstring of an AST node.

    Args:
        node: AST node to check

    Returns:
        tuple: (bool, str) - (has_valid_docstring, error_message)
    """
    docstring = ast.get_docstring(node)
    if not docstring:
        return False, "missing docstring"

    try:
        parsed = parse(docstring, DocstringStyle.GOOGLE)

        # Check for basic docstring components
        issues = []
        if not parsed.short_description:
            issues.append("missing short description")

        # For functions and methods, check parameters
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            issues.extend(_check_function_params(node, parsed))

        if issues:
            return False, "; ".join(issues)
        return True, ""

    except Exception as e:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Error parsing docstring: {e.__class__.__name__}: {e}. {docstring}",
        )
        return False, "invalid Google style format"


def _check_file(file_path):
    """Check a single Python file for docstring issues.

    Args:
        file_path: Path to the Python file to check

    Returns:
        list: List of docstring issues found
    """
    issues = []
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            tree = ast.parse(f.read())

        # Check module docstring
        is_valid, error = _parse_docstring(tree)
        if not is_valid:
            issues.append(f"In {file_path}:\n  Module: {error}")

        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                is_valid, error = _parse_docstring(node)
                if not is_valid:
                    issues.append(
                        f"In {file_path}:\n"
                        f"  Line {node.lineno}: "
                        f"{node.__class__.__name__} '{node.name}' - "
                        f"{error}"
                    )

        return issues
    except Exception as e:  # noqa: BLE001
        return [f"Error processing {file_path}: {str(e)}"]


def _write_results(output_file, results, all_files):
    """Write docstring check results to file.

    Args:
        output_file: Path to output file
        results: List of docstring issues
        all_files: List of all Python files checked
    """
    with open(output_file, "w", encoding='utf-8') as f:
        if not results:
            f.write("All Python files have valid Google style docstrings! \n")
        else:
            f.write("Docstring issues found:\n\n")
            current_file = None
            for issue in results:
                if issue.startswith("In "):
                    file_path, message = issue.split(":\n")
                    if current_file != file_path:
                        current_file = file_path
                        f.write(f"\n{file_path}:\n")
                    f.write(message + "\n")
                else:
                    f.write(issue + "\n")

            # Count files excluding venv and site-packages
            valid_files = [
                f for f in all_files if ".venv" not in str(f) and "site-packages" not in str(f)
            ]
            f.write(f"\nTotal files checked: {len(valid_files)}")
            f.write(f"\nTotal issues found: {len(results)}")


def check_docstrings(path, output_file):
    """Check Python files for docstring presence and Google style compliance.

    Performs a recursive analysis of Python files in the specified directory,
    validating both the presence of docstrings and their adherence to Google
    style formatting guidelines.

    Args:
        path: Path to the directory containing Python files to check.
            Must be a valid directory path.
        output_file: File path where the analysis results will be written.
            Will be created if it doesn't exist.

    Returns:
        None: This function does not return a value.

    Raises:
        FileNotFoundError: If the input path doesn't exist.
        PermissionError: If there are insufficient permissions to read files
            or write to output_file.
    """
    try:
        import importlib.util

        if importlib.util.find_spec("docstring_parser") is None:
            logger.log_agnostic(
                "ERROR",
                "docstring_parser not found. "
                "Please install it using: pip install docstring_parser",
            )
            raise ImportError(
                "Required package 'docstring_parser' is not installed. "
                "Please run: pip install docstring_parser"
            )

    except Exception as e:  # noqa: BLE001
        logger.log_agnostic("ERROR", f"Error importing docstring_parser: {str(e)}")
        raise

    # Find all Python files
    all_files = list(Path(path).rglob("*.py"))
    results = []

    # Check each file
    for file_path in all_files:
        if ".venv" not in str(file_path) and "site-packages" not in str(file_path):
            file_issues = _check_file(file_path)
            if file_issues:
                results.extend(file_issues)

    # Write results
    _write_results(output_file, results, all_files)

    logger.log_agnostic("INFO", f"Docstring check results written to {output_file}")


def create_transformation_temp_path(file_name: str) -> str:
    """
    Create a temporary directory and file path for data transformation processing.

    Args:
        file_name (str): Name of the file to be processed

    Returns:
        temp_file_path (str): Path to the temporary file
    """
    # Get middleware config based on environment
    middleware_config = app_settings["processing_middleware"]["middleware"][
        os.getenv("PROCESSING_MIDDLEWARE", "ec2_instance")
    ]

    # Get root path and folder name from config
    root_path = middleware_config["root_path"]
    folder_name = middleware_config["folder_name"]

    # Create full path by joining root_path and folder_name
    base_path = os.path.join(root_path, folder_name)
    input_dir = os.path.join(base_path, "data_transformation_input")

    # Create temp directory path under the base path with unique identifier
    temp_dir = os.path.join(input_dir, f"temp_{str(uuid.uuid1())}")

    # Create temp directory if it doesn't exist
    os.makedirs(temp_dir, exist_ok=True)

    # Create temp file path with unique identifier
    temp_file_path = os.path.join(temp_dir, file_name)

    return temp_file_path


def read_master_source_list() -> pd.DataFrame:
    """
    Read the master source list from parquet file.

    This function reads the master_source_list.parquet file which contains
    information about sources including their IDs, names, markets, and teams.

    Returns:
        pd.DataFrame: A DataFrame containing the following columns:
            - source_id: Source identifier
            - source_name: Short name of the source
            - source_long_name: Full name of the source
            - market: Market identifier
            - team: Team identifier

    Raises:
        OperationalError: If the file cannot be read or is not found
    """
    try:
        file_path = (
            Path(__file__).parent.parent / "data" / "parquet" / "master_source_list.parquet"
        )
        if not file_path.exists():
            raise FileNotFoundError(f"Master source list not found at {file_path}")

        df = pd.read_parquet(file_path)
        required_columns = ["source_id", "source_name", "source_long_name", "market", "team"]
        missing_columns = [col for col in required_columns if col not in df.columns]

        if missing_columns:
            raise ValueError(f"Missing required columns in master source list: {missing_columns}")

        return df

    except Exception as e:  # noqa: BLE001
        traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
        logger.log_agnostic(level="ERROR", message=traceback_json)
        raise OperationalError(
            "Error reading master source list",
            details={"error": str(e), "file_path": str(file_path)},
        ) from e


def is_valid_uuid(uuid_to_test: str, version: int = 4) -> bool:
    """
    Check if uuid_to_test is a valid UUID string.

    Args:
        uuid_to_test (str): The string to validate as UUID
        version (int, optional): UUID version to check against. Defaults to 4.

    Returns:
        bool: True if uuid_to_test is a valid UUID string of the specified version,
              False otherwise.

    Examples:
        >>> is_valid_uuid('c9bf9e57-1685-4c89-bafb-ff5af830be8a')
        True
        >>> is_valid_uuid('c9bf9e58')
        False
    """
    try:
        uuid_obj = UUID(uuid_to_test, version=version)
    except ValueError:
        return False
    return str(uuid_obj) == uuid_to_test


def validate_date_range(
    start_date: str | None, end_date: str | None, specified_range: bool = False
) -> None:
    """
    Validate a date range for data transformation.

    Args:
        start_date (str | None): Start date in DD-MM-YYYY HH:MM format
        end_date (str | None): End date in DD-MM-YYYY HH:MM format
        specified_range (bool): Whether a date range is required. Defaults to False.

    Raises:
        ValidationError: If dates are invalid or start_date is later than end_date
    """
    if not specified_range:
        return

    if not start_date or not end_date:
        raise ValidationError(
            "Both start_date and end_date are required when specified_range is True"
        )

    try:
        start_dt = datetime.datetime.strptime(start_date, '%d-%m-%Y %H:%M')
        end_dt = datetime.datetime.strptime(end_date, '%d-%m-%Y %H:%M')

        if start_dt > end_dt:
            raise ValidationError("start_date cannot be later than end_date")
    except ValueError as e:
        raise ValidationError("Invalid date format. Use DD-MM-YYYY HH:MM format") from e


if __name__ == "__main__":
    # Get the directory of the current script
    current_dir = os.path.dirname(os.path.abspath(__file__))

    # Construct the path to the root directory (two levels up)
    root_dir = os.path.abspath(os.path.join(current_dir, "..", ".."))

    # Add the 'src' directory to the Python path
    sys.path.insert(0, os.path.join(root_dir, "src"))

    # Specify the output file path
    output_file = os.path.join(root_dir, "docstring_check.txt")

    check_docstrings(root_dir, output_file)
