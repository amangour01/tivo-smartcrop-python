"""Main module for the Xperi Consolidated Microservices API.

This module provides the main entry points and HTTP endpoints for multiple integrated services:
- Data Transformation Engine: Handles data preprocessing and transformation tasks
- Data Matching Engine: Performs data matching and deduplication
- Data Quality Engine: Ensures data quality and validation
- Report Validation Engine: Validates and processes reports
- Virtual Assistant: Provides AI-powered assistance
"""

# Import the proper health check function
from src.handlers.generic_handlers import health_check
import json
import os
import datetime
import sys
import contextlib
from typing import Callable, Dict, List, Optional
import uuid
from uuid import uuid1, uuid4
import uvicorn
from fastapi import FastAPI, Query, Request, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, RedirectResponse, StreamingResponse
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException

from src.handlers.generic_handlers import get_latest_log, list_jobs, job_details
from src.app.smartcrop.handlers import (
    image_handlers as smartcrop_image,
    user_handlers as smartcrop_user,
    role_handlers as smartcrop_role,
    rule_handlers as smartcrop_rule,
    lookup_handlers as smartcrop_lookup,
    report_handlers as smartcrop_report,
    dashboard_handlers as smartcrop_dashboard,
)
from src.app.smartcrop_filewatcher.handlers import (
    ingestion_handlers as smartcrop_filewatcher,
    batch_handlers as smartcrop_filewatcher_batch,
)
from src.app.smartcrop_batchjob.handlers import batch_handlers as smartcrop_batchjob
from src.app.smartcrop_dumpdata.handlers import dump_handlers as smartcrop_dumpdata

from src.auth.auth import authenticate_request
from src.common.common import validate_request_body
from src.common.context import request_context
from src.common.exceptions import (
    AppBaseError,
    ConfigurationError,
    DatabaseConnectionError,
    OperationalError,
    ProgrammingError,
    TransactionError,
    ValidationError,
)
from src.common.responses import CustomJSONResponse
from src.common.validators import (
    validate_source_id,
    validate_source_name,
    validate_transformation_availablity,
    validate_file_type,
    validate_buzzcollect_source,
    validate_file_format,
    validate_file_keywords,
)
from src.core.log import logger
from src.utils.transaction import queue_job_transaction
from src.utils.utils import (
    traceback_to_dict,
    get_file_type,
    read_master_source_list,
    create_transformation_temp_path,
    validate_date_range,
)
from src.utils.utils import is_valid_uuid
from src.settings.config import app_settings, app_secrets

class CustomAPIRoute(APIRoute):
    """Custom API route class for error handling."""

    def __init__(self, *args, **kwargs):
        """Disable response model validation.

        Args:
            args: Positional arguments passed to the parent class.
            kwargs: Keyword arguments passed to the parent class.
        """
        kwargs["response_model"] = None  # Disable response model validation
        super().__init__(*args, **kwargs)

    def get_route_handler(self) -> callable:
        """Override the default route handler to handle exceptions.

        Returns:
            callable: A custom route handler function that wraps the original handler.
        """
        original_route_handler = super().get_route_handler()

        async def custom_route_handler(request: Request):
            """Handle exceptions that occur during request processing.

            Args:
                request (Request): The incoming FastAPI request object.

            Returns:
                Response: The processed response from the route handler.

            Raises:
                ValidationError: If request validation fails.
                ConfigurationError: If configuration is invalid.
                DatabaseConnectionError: If database connection fails.
                AppBaseError: For application-specific errors.
                Exception: For any other unexpected errors.
            """
            try:
                return await original_route_handler(request)
            except ValidationError:
                # Re-raise validation errors to be handled by the validation_exception_handler
                raise
            except ConfigurationError:
                # Re-raise configuration errors to be handled by the config_exception_handler
                raise
            except DatabaseConnectionError:
                # Re-raise database errors to be handled by the db_exception_handler
                raise
            except AppBaseError:
                # Re-raise application errors to be handled by the app_exception_handler
                raise
            except Exception:
                # Re-raise unknown exceptions to be handled by the global_exception_handler
                raise

        return custom_route_handler


app = FastAPI(title="Consolidated Microservices for Xperi")
app.router.route_class = CustomAPIRoute


@app.middleware("http")
async def api_prefix_middleware(request: Request, call_next: Callable) -> Response:
    """Add /api/ prefix to all endpoints.

    This middleware:
    1. Redirects root path (/) to /api/
    2. Strips /api/ prefix from incoming requests to match route handlers
    3. For requests without /api/ prefix, adds it to the response URL

    Args:
        request (Request): The incoming HTTP request.
        call_next (callable): The next middleware in the chain.

    Returns:
        Response: The processed response.
    """
    original_path = request.url.path

    # Handle root path redirect
    if original_path == "/":
        return RedirectResponse(url="/api/")

    # For paths that start with /api/, strip the prefix for processing
    # This allows the actual route handlers to work with their original paths
    if original_path.startswith("/api/"):
        # Strip /api/ prefix for internal processing
        path_without_prefix = original_path[4:]  # Remove /api/
        if path_without_prefix == "":
            path_without_prefix = "/"

        # Update the request path
        request.scope["path"] = path_without_prefix

    # Process the request
    response = await call_next(request)
    return response


# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Include SmartCrop routers (migrated from .NET API)
app.include_router(smartcrop_image.router, prefix="/smartcrop")
app.include_router(smartcrop_user.router, prefix="/smartcrop")
app.include_router(smartcrop_role.router, prefix="/smartcrop")
app.include_router(smartcrop_rule.router, prefix="/smartcrop")
app.include_router(smartcrop_lookup.router, prefix="/smartcrop")
app.include_router(smartcrop_report.router, prefix="/smartcrop")
app.include_router(smartcrop_dashboard.router, prefix="/smartcrop")
app.include_router(smartcrop_filewatcher.router, prefix="/smartcrop")
app.include_router(smartcrop_filewatcher_batch.router, prefix="/smartcrop")
app.include_router(smartcrop_batchjob.router, prefix="/smartcrop")
app.include_router(smartcrop_dumpdata.router, prefix="/smartcrop")


@app.middleware("http")
async def add_request_id_middleware(request: Request, call_next: Callable) -> Response:
    """Add request ID to response headers.
    Middleware that adds a unique request ID to the response headers for request tracking.

    Args:
        request (Request): The incoming HTTP request.
        call_next (callable): The next middleware in the chain.

    Returns:
        Response: The response with request_id added to headers.
    """
    response = await call_next(request)
    request_context_var = request_context.get()
    request_id = request_context_var.get("request_id")
    if request_id:
        response.headers["X-Request-ID"] = request_id
    return response


# @app.middleware("http")
# async def custom_middleware(request: Request, call_next):
#     """Handle exceptions and logging in middleware.

#     Middleware that provides centralized exception handling and logging for all requests.

#     Args:
#         request (Request): The incoming HTTP request.
#         call_next (callable): The next middleware in the chain.

#     Returns:
#         Response: The processed response with error handling.

#     Raises:
#         AppBaseError: For application-specific errors.
#         OperationalError: For invalid request data.
#         ProgrammingError: For unexpected server errors.
#     """
#     try:
#         response = await call_next(request)
#         return response
#     except AppBaseError:
#         raise
#     except (ValueError, TypeError, AttributeError) as e:
#         traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
#         logger.log_agnostic(level="ERROR", message=traceback_json)
#         raise OperationalError("Invalid request data", details={"error": str(e)}) from e
#     except Exception as e:  # noqa: BLE001
#         # logger.error(f"Unexpected error: {e}", exc_info=True)
#         traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
#         logger.log_agnostic(
#             level="ERROR",
#             message=f"Unexpected server error: {str(e)}. Traceback: {traceback_json}",
#         )
#         raise ProgrammingError("Unexpected server error", details={"error": str(e)}) from e


async def main():
    """Run the FastAPI application.

    Configures and starts the application with uvicorn server.

    Returns:
        None
    """
    host = os.getenv("API_HOST", "127.0.0.1")  # Default to localhost
    port = int(os.getenv("API_PORT", "8080"))

    # Log the binding information
    logger.log_agnostic(
        level="INFO",
        message=(
            f"Starting server on {host}:{port}. "
            "Set API_HOST and API_PORT environment variables to change the binding."
        ),
    )
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
