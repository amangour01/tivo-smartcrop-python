"""
This module provides context variables for request tracking and other contextual information.
"""

import contextvars

# Request context with immutable default
request_context = contextvars.ContextVar("request_context", default=None)


def get_context() -> dict:
    """Get the current request context, initializing if needed.

    Returns:
        dict: The current request context dictionary
    """
    context = request_context.get()
    if context is None:
        context = {
            "job_id": None,  # Main job ID (same as request_id for standalone)
            "request_id": None,  # Current request ID
            "parent_request_id": None,  # Parent request ID (null for standalone/parent)
            "step_number": None,  # Step number (null for standalone)
            "timestamp": None,  # Operation timestamp
            "status": None,  # Current status
            "function": {"name": None, "input_parameters": {}},  # Function details
        }
        request_context.set(context)
    return context
