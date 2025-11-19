"""Custom response classes for the API."""

from typing import Any
import orjson
from fastapi.responses import JSONResponse
from src.common.context import get_context


class CustomJSONResponse(JSONResponse):
    """Custom JSON response that automatically includes request context information."""

    media_type = "application/json"

    def render(self, content: Any) -> bytes:
        """Render the response content with context information included.

        Args:
            content: The content to be rendered in the response

        Returns:
            bytes: The rendered response content with context information added if available
        """
        if content is None:
            content = {}
        if isinstance(content, dict):
            context = get_context() or {}
            if context.get("request_id"):
                context_info = {
                    "job_id": context.get("job_id"),
                    "request_id": context.get("request_id"),
                    "parent_request_id": context.get("parent_request_id"),
                    "step_number": context.get("step_number"),
                    "function": (
                        {
                            "name": context.get("function", {}).get("name"),
                            "input_parameters": (
                                context.get("function", {}).get("input_parameters", {})
                            ),
                        }
                        if context.get("function", {}).get("name")
                        else None
                    ),
                }
                # For error responses, add context at top level
                if "error" in content:
                    content.update(context_info)
                # For success responses, wrap content in result
                else:
                    content = {**context_info, "result": content}

        # Use orjson for serialization with optimized options
        return orjson.dumps(
            content,
            option=(
                orjson.OPT_NON_STR_KEYS  # Allow non-string dictionary keys
                | orjson.OPT_SERIALIZE_NUMPY  # Handle numpy arrays
                | orjson.OPT_UTC_Z  # Format datetime in UTC
            ),
        )
