"""
This module provides common functionalities for the application.
It includes decorators for validating request bodies against the OpenAPI specification.
"""

import functools
import json
from jsonschema import validate, ValidationError
from src.core.log import logger
from src.settings.config import app_settings
import yaml
import os
from fastapi import Request
from functools import wraps
from src.common.traceback_utils import traceback_to_dict
import sys
from src.common.exceptions import OperationalError
from src.common.responses import CustomJSONResponse
from json.decoder import JSONDecodeError
import inspect


def type_check(**type_hints):
    """Type checking decorator factory.

    Args:
        type_hints (dict): Keyword arguments mapping parameter names to their expected types.

    Returns:
        callable: A decorator that performs type checking on function arguments.

    Raises:
        TypeError: If argument types don't match the expected types.
    """

    def decorator(func):
        """Decorate a function with type checking.

        Args:
            func (callable): The function to be decorated.

        Returns:
            callable: The decorated function.
        """

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            """Wrapper function that performs type checking.

            Args:
                args: Positional arguments to check.
                kwargs: Keyword arguments to check.

            Returns:
                Any: Result of the wrapped function.

            Raises:
                TypeError: If argument types don't match expected types.
            """
            try:
                # Get function signature
                sig = inspect.signature(func)
                bound_args = sig.bind(*args, **kwargs)
                bound_args.apply_defaults()

                # Check each argument against its type hint
                for param_name, value in bound_args.arguments.items():
                    if param_name in type_hints:
                        expected_type = type_hints[param_name]
                        if not isinstance(value, expected_type):
                            raise TypeError(
                                f'Argument {param_name} '
                                f'(value: {value}) is not of type {expected_type.__name__}'
                            )

                return func(*args, **kwargs)
            except Exception as e:  # noqa: BLE001
                traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
                logger.log_agnostic(level="ERROR", message=traceback_json)
                error_msg = f"Type check error: {str(e)}"
                logger.log_agnostic(level="ERROR", message=error_msg)
                # Wrap the error in our custom TypeError with details
                raise TypeError(error_msg) from e

        return wrapper

    return decorator


@type_check(file_path=str)
def check_if_file_exists(file_path):
    """Check if a file exists at the specified path.

    Args:
        file_path (str): Path to the file to check.

    Returns:
        bool: True if file exists, False otherwise.
    """
    return os.path.exists(file_path)


def _load_api_spec():
    """Load the OpenAPI specification from file.

    Returns:
        dict: Loaded API specification as a dictionary.
    """
    documentation_config = app_settings['documentation_config'][0]
    with open(documentation_config['documentation_path'], 'r') as file:
        return yaml.safe_load(file)


def _get_schema_for_path(api_spec, path):
    """Get the request body schema for a specific API path.

    Args:
        api_spec (dict): The loaded API specification.
        path (str): The API endpoint path.

    Returns:
        dict: Schema for the request body, or None if not found.
    """
    path_spec = api_spec['paths'].get(path, {})
    request_body_spec = path_spec.get('post', {}).get('requestBody', {})
    return request_body_spec.get('content', {}).get('application/json', {}).get('schema', {})


def _handle_enum_validation_error(error_msg, schema, request_data):
    """Handle validation errors for enum fields.

    Args:
        error_msg (str): Original validation error message.
        schema (dict): Schema containing enum definitions.
        request_data (dict): Request data that failed validation.

    Returns:
        str: Formatted error message with enum options.
    """
    if "'enum'" not in error_msg:
        return None

    for field, field_schema in schema.get('properties', {}).items():
        if (
            'enum' in field_schema
            and field in request_data
            and request_data[field] not in field_schema['enum']
        ):
            return (
                f"ValidationError | Invalid value for field '{field}'. "
                f"Expected one of {field_schema['enum']}; "
                f"instead, got '{request_data[field]}'"
            )
    return None


def _handle_required_fields_error(schema, request_data):
    """Handle validation errors for missing required fields.

    Args:
        schema (dict): Schema containing required field definitions.
        request_data (dict): Request data that failed validation.

    Returns:
        str: Error message listing missing required fields.
    """
    if 'required' not in schema:
        return None

    return (
        "ValidationError | Expected parameters: ["
        + ", ".join(list(schema["required"]))
        + "]. Received parameters: ["
        + ", ".join(list(request_data.keys()))
        + "]."
    )


def validate_request_body(path):
    """Decorator to validate request body against OpenAPI schema.

    Args:
        path (str): API endpoint path to validate against.

    Returns:
        callable: Decorator function for request validation.
    """

    def decorator(func):
        """Wrap the endpoint function with request validation.

        Args:
            func (callable): Endpoint function to be decorated.

        Returns:
            callable: Wrapped function with request validation.
        """

        @wraps(func)
        async def wrapper(request: Request):
            """Validate request body before calling the endpoint.

            Args:
                request (Request): FastAPI request object.

            Returns:
                Any: Response from the endpoint function.

            Raises:
                ValidationError: If request body fails validation.
            """
            try:
                # Load the OpenAPI specification and get schema
                api_spec = _load_api_spec()
                schema = _get_schema_for_path(api_spec, path)

                try:
                    # Get the request data
                    if request.method == 'POST':
                        request_data = await request.json()
                    else:
                        return await func(request)

                    # Validate the request data against the schema
                    validate(instance=request_data, schema=schema)
                    logger.log_agnostic(
                        level="INFO", message="Request data validated successfully."
                    )
                except ValidationError as e:
                    traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
                    logger.log_agnostic(level="ERROR", message=traceback_json)

                    # Try to get a specific error message
                    msg = _handle_enum_validation_error(str(e), schema, request_data)
                    if msg:
                        return CustomJSONResponse(status_code=400, content={"error": msg})

                    msg = _handle_required_fields_error(schema, request_data)
                    return CustomJSONResponse(status_code=400, content={"error": msg})

                except JSONDecodeError:
                    traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
                    logger.log_agnostic(level="ERROR", message=traceback_json)
                    msg = f"Bad Request: Invalid JSON in request body: {await request.body()}"
                    logger.log_agnostic(level="INFO", message=msg)
                    return CustomJSONResponse(status_code=400, content={"error": msg})

                # If validation passes, call the original function
                return await func(request)

            except Exception as e:  # noqa: BLE001
                traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
                logger.log_agnostic(level="ERROR", message=traceback_json)
                raise OperationalError("Invalid request data", details={"error": str(e)}) from e

        return wrapper

    return decorator


def get_db_connection_parameters(app_secrets: dict, app_settings: dict, instance_id: str) -> dict:
    """
    Get database connection parameters.

    Args:
        app_secrets (dict): The application secrets.
        app_settings (dict): The application settings.
        instance_id (str): The ID of the instance.
    Returns:
        dict: The database connection parameters.
    """
    instance_connection_name = None
    db_name = None
    db_port = None
    db_user = None
    db_password = None
    # Get connection parameters from `app_settings`
    for db in app_settings['database_config']['databases']:
        if db.get('instance_id') == instance_id:
            instance_connection_name = db.get("instance_connection_name")
            instance_id = db.get("instance_id")
            db_name = db.get("db_name")
            db_port = db.get("db_port")
            db_user = db.get("db_user")
    # Get connection parameters from `app_secrets`
    for db in app_secrets['database_config']['databases']:
        if db.get('instance_id') == instance_id:
            db_password = db.get("db_password")
    connection_parameters = {
        "instance_connection_name": instance_connection_name,
        "instance_id": instance_id,
        "db_name": db_name,
        "db_port": db_port,
        "db_user": db_user,
        "db_password": db_password,
    }
    return connection_parameters
