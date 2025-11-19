"""
This module provides authentication functionalities including
creating responses for missing or invalid authorization headers,
checking bearer tokens, and authenticating requests.
"""

from src.settings.config import app_secrets
from fastapi import Request, HTTPException
from src.common.responses import CustomJSONResponse
from src.core.log import logger
from src.utils.utils import traceback_to_dict
from src.common.exceptions import (
    AppBaseError,
    OperationalError,
    ConfigurationError,
)
import sys
import json
import functools
import os


# todo: Get bearer tokens from a cloud storage bucket.
def create_missing_auth_header_response():
    """Create response for missing authorization header.

    Returns:
        CustomJSONResponse: JSON response with 401 status code and error message.
    """
    logger.log_agnostic(level="ERROR", message="Missing Authorization header.")
    return CustomJSONResponse(status_code=401, content={"error": "Missing Authorization header."})


def create_invalid_auth_token():
    """Create response for invalid authorization token.

    Returns:
        CustomJSONResponse: JSON response with 401 status code and error message.
    """
    logger.log_agnostic(level="ERROR", message="Invalid bearer token.")
    return CustomJSONResponse(status_code=401, content={"error": "Invalid bearer token."})


def check_bearer_token(deployment_environment, token):
    """Check if the bearer token is valid.

    Args:
        deployment_environment (str): Current deployment environment.
        token (str): Bearer token to validate.

    Returns:
        bool: True if token is valid, False otherwise.
    """
    for token_key, token_value in app_secrets["access_tokens"].items():
        if token_key == deployment_environment and token == token_value:
            return True
    return False


class AuthenticationError(OperationalError):
    """Exception raised for authentication related errors."""

    def __init__(self, message=None, details=None):
        """Initialize authentication error.

        Args:
            message (str, optional): Auth error message. Defaults to None.
            details (dict, optional): Additional error details. Defaults to None.
        """
        super().__init__(message or "Authentication failed", details)


def authenticate_request(func):
    """Decorator to authenticate API requests.

    Args:
        func (callable): Function to be decorated.

    Returns:
        callable: Wrapped function that performs authentication.
    """

    @functools.wraps(func)
    async def wrapper(request: Request, *args, **kwargs):
        """Validate authentication before executing the endpoint.

        Args:
            request (Request): FastAPI request object.
            args: Additional positional arguments passed to the endpoint.
            kwargs: Additional keyword arguments passed to the endpoint.

        Returns:
            Any: Response from the endpoint function if authentication succeeds.
        """
        try:
            auth_header = request.headers.get('Authorization')
            if not auth_header:
                raise AuthenticationError("Missing Authorization header")

            try:
                scheme, token = auth_header.split()
                if scheme.lower() != 'bearer':
                    raise AuthenticationError("Invalid authentication scheme")
            except ValueError as e:
                traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
                logger.log_agnostic(level="ERROR", message=traceback_json)
                raise AuthenticationError("Invalid authorization header format") from e

            deployment_environment = os.getenv("DEPLOYMENT_CONFIG__ENVIRONMENT")
            if not check_bearer_token(deployment_environment, token):
                raise AuthenticationError("Invalid token")

            return await func(request, *args, **kwargs)
        except AuthenticationError as e:
            return CustomJSONResponse(status_code=401, content={"error": str(e)})
        except HTTPException:
            raise
        except AppBaseError:
            raise
        except Exception as e:  # noqa: BLE001
            traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
            logger.log_agnostic(level="ERROR", message=traceback_json)
            raise ConfigurationError(
                "Authentication system error", details={"error": str(e)}
            ) from e

    return wrapper
