"""
A thread pool for managing concurrent job processing.

This module provides a thread pool executor for running jobs in the background,
along with functions for tracking job status in a thread-safe manner.
"""

import concurrent.futures
import functools
import threading
from typing import Any, Callable, Dict

# Thread-safe job status tracking
job_status_lock = threading.Lock()
job_statuses: Dict[str, Dict[str, Any]] = {}

# Create a thread pool executor
thread_pool = concurrent.futures.ThreadPoolExecutor(
    max_workers=16, thread_name_prefix="report_processor_"
)


def get_job_status(job_id: str) -> Dict[str, Any]:
    """
    Get the current status of a job.

    Args:
        job_id: The ID of the job to check.

    Returns:
        A dictionary containing the job's status.
    """
    with job_status_lock:
        return job_statuses.get(job_id, {})


def update_job_status(job_id: str, status: Dict[str, Any]) -> None:
    """
    Update the status of a job.

    Args:
        job_id: The ID of the job to update.
        status: A dictionary containing the new status.
    """
    with job_status_lock:
        job_statuses[job_id] = status


def submit_job(func: Callable[..., Any], *args: Any, **kwargs: Any) -> concurrent.futures.Future:
    """
    Submit a job to the thread pool.

    Args:
        func: The function to execute.
        args: Positional arguments for the function.
        kwargs: Keyword arguments for the function.

    Returns:
        A Future object representing the job's execution.
    """
    return thread_pool.submit(func, *args, **kwargs)


def track_job_status(func: Callable[..., Any]) -> Callable[..., Any]:
    """
    A decorator to track the status of a job being processed in a thread.

    It updates the job's status to 'processing', 'completed', or 'failed'
    and logs the result or error.

    Args:
        func: The function to wrap.

    Returns:
        The wrapped function.
    """

    @functools.wraps(func)
    def wrapper(job_id: str, *args: Any, **kwargs: Any) -> Any:
        """
        The wrapper function that executes the job and updates its status.

        Args:
            job_id (str): The ID of the job.
            args: Positional arguments for the wrapped function.
            kwargs: Keyword arguments for the wrapped function.

        Returns:
            Any: The result of the wrapped function.
        """
        try:
            update_job_status(job_id, {"status": "processing", "progress": 0})
            result = func(job_id, *args, **kwargs)
            update_job_status(job_id, {"status": "completed", "progress": 100, "result": result})
            return result
        except Exception as e:
            update_job_status(job_id, {"status": "failed", "error": str(e)})
            raise

    return wrapper
