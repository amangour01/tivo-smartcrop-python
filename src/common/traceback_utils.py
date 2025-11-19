"""
Module for traceback and error handling utilities.
"""

import traceback


def traceback_to_dict(exc_info_param: tuple) -> dict:
    """
    Convert a traceback object to a dictionary.

    Args:
        exc_info_param: The exception information.

    Returns:
        dict: The traceback information.
    """
    exc_type, exc_value, exc_traceback = exc_info_param
    return {
        'type': str(exc_type.__name__),
        'message': str(exc_value),
        'traceback': traceback.format_exception(exc_type, exc_value, exc_traceback),
    }
