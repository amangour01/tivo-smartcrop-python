"""
Generic handlers module for common functionality across different applications.

This module provides reusable handler functions that can be used across different
application domains. It includes handlers for common operations like:
- Job management and tracking
- Status querying
- Generic data operations

These handlers are designed to be domain-agnostic and can be imported and used
by any application-specific handler module that needs common functionality.

Functions in this module follow these conventions:
- Use FastAPI for request/response handling
- Return CustomJSONResponse objects
- Include proper error handling and logging
- Support async/await patterns
"""

from src.common.common import type_check
from fastapi import Request
from src.cloud_services.aws.aws_wrapper import aws__boto_wrapper
from src.settings.config import aws_service_account
from src.common.responses import CustomJSONResponse
from src.core.log import logger
import asyncio
from src.utils.utils import traceback_to_dict, convert_dynamodb_item
import json
from src.common.exceptions import OperationalError
import sys
import glob
import collections
import platform
from datetime import datetime
from src.common.exceptions import AppBaseError
import os
import psutil
import socket
import time
from src.handlers.gsi_optimized_handlers import query_jobs_by_gsi


async def _get_total_count_by_gsi(table, job_app: str, gsi_name: str) -> int:
    """Get total count of items efficiently using GSI query with Select=COUNT.

    Args:
        table: DynamoDB table resource
        job_app: Job application to filter by
        gsi_name: Name of the GSI (default: JobAppTimestampIndex)

    Returns:
        int: Total count of items matching the job_app
    """
    total_count = 0
    last_evaluated_key = None

    while True:
        query_kwargs = {
            "IndexName": gsi_name,
            "KeyConditionExpression": "job_app = :app",
            "ExpressionAttributeValues": {":app": job_app},
            "Select": "COUNT",  # Only return count, not items
        }

        if last_evaluated_key:
            query_kwargs["ExclusiveStartKey"] = last_evaluated_key

        response = await asyncio.to_thread(table.query, **query_kwargs)
        total_count += response.get("Count", 0)

        last_evaluated_key = response.get("LastEvaluatedKey")
        if not last_evaluated_key:
            break

    return total_count


async def _query_jobs_by_gsi_with_limit(
    table, job_app: str, page: int, page_size: int, gsi_name: str
) -> list:
    """Query jobs using GSI with efficient pagination using larger batch sizes.

    Args:
        table: DynamoDB table resource
        job_app: Job application to filter by
        page: Page number
        page_size: Items per page
        gsi_name: Name of the GSI

    Returns:
        list: Items for the requested page
    """
    items_to_skip = (page - 1) * page_size
    items_needed = page_size
    result_items = []
    last_evaluated_key = None
    items_processed = 0

    # Use larger batch sizes for better performance on high page numbers
    batch_size = max(1000, items_to_skip // 10) if items_to_skip > 10000 else 1000

    while len(result_items) < items_needed:
        query_kwargs = {
            "IndexName": gsi_name,
            "KeyConditionExpression": "job_app = :app",
            "ExpressionAttributeValues": {":app": job_app},
            "ScanIndexForward": False,  # Newest first
            "Limit": batch_size,
        }

        if last_evaluated_key:
            query_kwargs["ExclusiveStartKey"] = last_evaluated_key

        response = await asyncio.to_thread(table.query, **query_kwargs)
        batch_items = response.get("Items", [])

        if not batch_items:
            break

        # Process this batch
        for item in batch_items:
            if items_processed < items_to_skip:
                items_processed += 1
                continue

            if len(result_items) < items_needed:
                result_items.append(item)

            if len(result_items) >= items_needed:
                break

        last_evaluated_key = response.get("LastEvaluatedKey")
        if not last_evaluated_key or len(result_items) >= items_needed:
            break

    return result_items


async def _query_jobs_by_gsi_simple_pagination(
    table, job_app: str, page: int, page_size: int, gsi_name: str
) -> list:
    """Ultra-fast pagination using parallel segment queries for high page numbers.

    Args:
        table: DynamoDB table resource
        job_app: Job application to filter by
        page: Page number
        page_size: Items per page
        gsi_name: Name of the GSI

    Returns:
        list: Items for the requested page
    """
    items_to_skip = (page - 1) * page_size

    # For very high page numbers, use parallel segment approach
    if page > 100:
        return await _parallel_segment_pagination(table, job_app, page, page_size, gsi_name)

    # For lower pages, use optimized sequential approach
    result_items = []
    last_evaluated_key = None
    items_processed = 0
    batch_size = 4000

    while len(result_items) < page_size:
        query_kwargs = {
            "IndexName": gsi_name,
            "KeyConditionExpression": "job_app = :app",
            "ExpressionAttributeValues": {":app": job_app},
            "ScanIndexForward": False,
            "Limit": batch_size,
        }

        if last_evaluated_key:
            query_kwargs["ExclusiveStartKey"] = last_evaluated_key

        response = await asyncio.to_thread(table.query, **query_kwargs)
        batch_items = response.get("Items", [])

        if not batch_items:
            break

        for item in batch_items:
            if items_processed < items_to_skip:
                items_processed += 1
                continue

            if len(result_items) < page_size:
                result_items.append(item)
            else:
                break

        if len(result_items) >= page_size:
            break

        last_evaluated_key = response.get("LastEvaluatedKey")
        if not last_evaluated_key:
            break

    return result_items


async def _parallel_segment_pagination(
    table, job_app: str, page: int, page_size: int, gsi_name: str
) -> list:
    """Use optimized single query with maximum batch size for high page numbers.

    Args:
        table: DynamoDB table resource
        job_app: Job application to filter by
        page: Page number
        page_size: Items per page
        gsi_name: Name of the GSI

    Returns:
        list: Items for the requested page
    """
    items_to_skip = (page - 1) * page_size

    # For very high page numbers, get all items at once with maximum efficiency
    all_items = []
    last_evaluated_key = None

    while True:
        query_kwargs = {
            "IndexName": gsi_name,
            "KeyConditionExpression": "job_app = :app",
            "ExpressionAttributeValues": {":app": job_app},
            "ScanIndexForward": False,  # Newest first
            "Limit": 4000,  # Maximum batch size
        }

        if last_evaluated_key:
            query_kwargs["ExclusiveStartKey"] = last_evaluated_key

        response = await asyncio.to_thread(table.query, **query_kwargs)
        batch_items = response.get("Items", [])
        all_items.extend(batch_items)

        # If we have enough items for the requested page, we can stop early
        if len(all_items) >= items_to_skip + page_size:
            break

        last_evaluated_key = response.get("LastEvaluatedKey")
        if not last_evaluated_key:
            break

    # Return the specific page directly from the collected items
    start_idx = items_to_skip
    end_idx = start_idx + page_size
    return all_items[start_idx:end_idx] if len(all_items) > start_idx else []


@type_check(request=Request)
async def list_jobs(
    job_app: str,
    page: int = 1,
    page_size: int = 25,
    sort_by: str = "timestamp",
    sort_order: str = "desc",
    all_jobs: bool = False,
) -> dict:
    """Get jobs from DynamoDB where `job_app` is specified with pagination and sorting

    Args:
        job_app (str): The job application (e.g., data_transformation, data_validation, etc.)
        page (int, optional): Page number for pagination. Defaults to 1.
        page_size (int, optional): Number of items per page. Defaults to 25.
        sort_by (str, optional): Field to sort by. Defaults to "timestamp".
        sort_order (str, optional): Sort order, "asc" or "desc". Defaults to "desc".
        all_jobs (bool, optional): If True, returns all jobs without pagination. Defaults to False.

    Returns:
        dict: Dictionary containing jobs with their status and metadata
    """
    try:
        if all_jobs:
            logger.log_agnostic(level="INFO", message=f"Fetching all {job_app} jobs...")
        else:
            logger.log_agnostic(
                level="INFO", message=f"Fetching {job_app} jobs (page {page}, size {page_size})..."
            )
        dynamodb = aws__boto_wrapper.dynamodb_instance()
        table = dynamodb.Table(aws_service_account["dynamodb"])

        # Use GSI for optimal performance - 4-5x faster than scan
        gsi_name = "job_app-timestamp-index"

        if all_jobs:
            all_items = await query_jobs_by_gsi(table, job_app, gsi_name)
            total_items = len(all_items)
        else:
            # Get total count and items with simple approach
            total_items = await _get_total_count_by_gsi(table, job_app, gsi_name)
            all_items = await _query_jobs_by_gsi_simple_pagination(
                table, job_app, page, page_size, gsi_name
            )
        items = all_items

        # Convert DynamoDB items to JSON-serializable format
        converted_items = convert_dynamodb_item(items)

        # Sort items based on the specified field and order
        valid_sort_fields = ["timestamp", "status", "job_id"]
        sort_field = sort_by if sort_by in valid_sort_fields else "timestamp"

        # Handle nested fields in function object if needed
        if "." in sort_field:
            parent_field, child_field = sort_field.split(".", 1)
            sorted_items = sorted(
                converted_items,
                key=lambda x: x.get(parent_field, {}).get(child_field, ""),
                reverse=(sort_order.lower() == "desc"),
            )
        else:
            sorted_items = sorted(
                converted_items,
                key=lambda x: x.get(sort_field, ""),
                reverse=(sort_order.lower() == "desc"),
            )

        # If all_jobs is True, return all items without pagination
        if all_jobs:
            logger.log_agnostic(
                level="INFO",
                message=f"Successfully fetched all {total_items} {job_app} jobs",
            )
            return {
                "jobs": sorted_items,
                "count": total_items,
            }

        # For pagination, we already have the right items and total count
        total_pages = (total_items + page_size - 1) // page_size if total_items > 0 else 1
        current_page = max(1, min(page, total_pages))

        # Items are already paginated from the query
        paginated_items = sorted_items

        logger.log_agnostic(
            level="INFO",
            message=(
                f"Successfully fetched {len(paginated_items)} {job_app} "
                f"jobs (page {current_page}/{total_pages})"
            ),
        )

        return {
            "jobs": paginated_items,
            "count": total_items,
            "pagination": {
                "page": current_page,
                "page_size": page_size,
                "total_pages": total_pages,
                "total_items": total_items,
            },
        }
    except Exception as e:  # noqa: BLE001
        traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
        error_msg = str(e)
        logger.log_agnostic(
            level="ERROR",
            message=f"Error fetching jobs: {error_msg}",
            extra_fields={
                "error": error_msg,
                "traceback": traceback_json,
            },
        )
        raise OperationalError(f"Failed to fetch jobs: {error_msg}") from e


@type_check(request=Request)
async def job_details(job_app: str, job_id: str) -> CustomJSONResponse:
    """Get  job details from DynamoDB where `job_app` and `job_id` is data_transformation

    Args:
        job_app (str): The job application (e.g., data_transformation, data_validation, etc.)
        job_id (str): The job ID to retrieve details for

    Returns:
        CustomJSONResponse: List of all jobs with their status
    """
    try:
        logger.log_agnostic(level="INFO", message=f"Fetching {job_id} from {job_app} jobs...")
        dynamodb = aws__boto_wrapper.dynamodb_instance()
        table = dynamodb.Table(aws_service_account["dynamodb"])

        # Use query for retrieval using job_id as partition key
        # (table has composite key: job_id + timestamp)
        response = await asyncio.to_thread(
            table.query,
            KeyConditionExpression="job_id = :job_id",
            FilterExpression="job_app = :job_app",
            ExpressionAttributeValues={":job_id": job_id, ":job_app": job_app},
            ConsistentRead=True,
        )

        # Get all items that match the job_id and job_app
        items = response.get("Items", [])

        # Convert DynamoDB items to JSON-serializable format
        converted_items = convert_dynamodb_item(items)

        logger.log_agnostic(
            level="INFO", message=f"Successfully fetched job_id:{job_id} from {job_app} jobs"
        )
        return CustomJSONResponse({"jobs": converted_items})
    except Exception as e:  # noqa: BLE001
        traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
        error_msg = str(e)
        logger.log_agnostic(
            level="ERROR",
            message=f"Error fetching job: {error_msg}",
            extra_fields={
                "error": error_msg,
                "traceback": traceback_json,
            },
        )
        raise OperationalError(f"Failed to fetch job: {error_msg}") from e


def _find_latest_log_file():
    """Find the most recent log file in the logs directory.

    Returns:
        tuple: (latest_file_path, error_response)
            - latest_file_path: Path to the latest log file, or None if not found
            - error_response: Error response if no valid files found, or None if successful
    """
    # Get all log files in the logs directory
    log_files = glob.glob("logs/*.jsonl")

    if not log_files:
        return None, CustomJSONResponse(
            {"error": "No log files found", "status": "error"}, status_code=404
        )

    # Extract timestamps from filenames and find the latest one
    latest_file = None
    latest_timestamp = None

    for file_path in log_files:
        file_name = os.path.basename(file_path)
        timestamp_str = None

        # Handle both naming patterns
        if "consolidated_microservices_log-" in file_name:
            timestamp_str = file_name.split("consolidated_microservices_log-")[1].split(".jsonl")[
                0
            ]
        elif "log-consolidated-microservice-" in file_name:
            timestamp_str = file_name.split("log-consolidated-microservice-")[1].split(".jsonl")[0]
        else:
            continue

        try:
            # Parse timestamp (format: YYYYMMDDTHHMMSS.SSS)
            timestamp = datetime.strptime(timestamp_str, "%Y%m%dT%H%M%S.%f")

            if latest_timestamp is None or timestamp > latest_timestamp:
                latest_timestamp = timestamp
                latest_file = file_path
        except ValueError:
            # Skip files with invalid timestamp format
            continue

    if not latest_file:
        return None, CustomJSONResponse(
            {"error": "No valid log files found", "status": "error"}, status_code=404
        )

    return latest_file, None


def _read_large_log_file(file_path, max_lines):
    """Read a large log file, returning only the last max_lines entries.

    Args:
        file_path: Path to the log file
        max_lines: Maximum number of lines to return

    Returns:
        tuple: (log_entries, is_truncated)
            - log_entries: List of parsed log entries
            - is_truncated: Whether the file was truncated
    """
    log_entries = []

    with open(file_path, "rb") as f:
        # Use a deque with maxlen to efficiently keep only the last max_lines
        last_lines = collections.deque(maxlen=max_lines)

        # First, count total lines to determine if truncation is needed
        f.seek(0, os.SEEK_END)
        f.seek(0, os.SEEK_SET)

        # Count lines efficiently
        line_count = sum(1 for _ in f)
        is_truncated = line_count > max_lines

        if is_truncated:
            # Reset file pointer and read all lines, keeping only the last max_lines
            f.seek(0, os.SEEK_SET)
            for line in f:
                last_lines.append(line)

            # Process the last max_lines
            for line in last_lines:
                try:
                    # Parse each line as JSON
                    log_entry = json.loads(line.decode("utf-8").strip())
                    log_entries.append(log_entry)
                except json.JSONDecodeError:
                    # Skip invalid JSON lines
                    continue
        else:
            # If file has fewer lines than max_lines, read normally
            f.seek(0, os.SEEK_SET)
            for line in f:
                try:
                    log_entry = json.loads(line.decode("utf-8").strip())
                    log_entries.append(log_entry)
                except json.JSONDecodeError:
                    continue

    return log_entries, is_truncated


def _read_small_log_file(file_path):
    """Read a small log file completely.

    Args:
        file_path: Path to the log file

    Returns:
        list: List of parsed log entries
    """
    log_entries = []

    with open(file_path, "r") as f:
        for line in f:
            try:
                # Parse each line as JSON
                log_entry = json.loads(line.strip())
                log_entries.append(log_entry)
            except json.JSONDecodeError:
                # Skip invalid JSON lines
                continue

    return log_entries


@type_check(request=Request)
async def get_latest_log(request: Request):
    """
    Get the contents of the latest log file as a JSON response.

    This endpoint finds the most recent log file in the logs directory,
    reads its contents, and returns them as a JSON array where each
    element is a parsed log entry. If a level parameter is provided,
    only log entries with that level will be returned.

    Args:
        request (Request): The FastAPI request object
            - level (optional): Filter logs by level (e.g., "ERROR", "INFO", "WARNING")

    Returns:
        Response: JSON response containing:
            - log_file: Name of the log file
            - entries: Array of log entries parsed from the file
            - is_filtered: Whether the logs were filtered by level
            - filter_level: The level used for filtering (if applicable)
    """
    try:
        # Get level parameter from query params if provided
        level = request.query_params.get("level")

        # Maximum number of lines to return if file is large
        max_lines = 500

        # Find the latest log file
        latest_file, error_response = _find_latest_log_file()
        if error_response:
            return error_response

        # Check file size to determine if we need to limit lines
        file_size = os.path.getsize(latest_file)
        file_is_large = file_size > 1024 * 1024  # Consider files > 1MB as large

        # Read the log file based on its size
        if file_is_large:
            log_entries, is_truncated = _read_large_log_file(latest_file, max_lines)
        else:
            log_entries = _read_small_log_file(latest_file)
            is_truncated = False

        # Filter logs by level if specified
        is_filtered = False
        if level:
            level = level.upper()  # Normalize level to uppercase
            filtered_entries = []
            for entry in log_entries:
                if entry.get("level") == level:
                    filtered_entries.append(entry)

            is_filtered = True
            total_entries_before_filter = len(log_entries)
            log_entries = filtered_entries

            logger.log_agnostic(
                level="INFO",
                message=f"Filtered logs by level: {level}. Found {len(log_entries)} "
                f"matching entries out of {total_entries_before_filter}.",
            )

        # Prepare and return the response
        return CustomJSONResponse(
            {
                "log_file": os.path.basename(latest_file),
                "entries": log_entries,
                "is_truncated": is_truncated,
                "total_entries": len(log_entries),
                "max_entries": max_lines if is_truncated else None,
                "is_filtered": is_filtered,
                "filter_level": level if is_filtered else None,
                "status": "success",
            }
        )
    except (OSError, ValueError, RuntimeError) as e:
        logger.log_agnostic(level="ERROR", message=str(e))
        raise AppBaseError(f"Error reading log file: {str(e)}") from e


def _get_system_info():
    """Get system information including CPU, memory, and disk usage.

    Returns:
        dict: Dictionary containing system information including:
            - hostname: System hostname
            - platform: Operating system name
            - platform_version: Operating system version
            - python_version: Python interpreter version
            - cpu: CPU information (count, usage percentage, per-CPU usage)
            - memory: Memory information (total, available, used in GB, usage percentage)
            - disk: Disk information (total, free, used in GB, usage percentage)
            - boot_time: System boot time as ISO format string
            - uptime_seconds: System uptime in seconds
    """
    return {
        "hostname": socket.gethostname(),
        "platform": platform.system(),
        "platform_version": platform.version(),
        "python_version": platform.python_version(),
        "cpu": {
            "count": os.cpu_count(),
            "usage_percent": psutil.cpu_percent(interval=0.1),
            "per_cpu_percent": psutil.cpu_percent(interval=0.1, percpu=True),
        },
        "memory": {
            "total_gb": round(psutil.virtual_memory().total / (1024**3), 2),
            "available_gb": round(psutil.virtual_memory().available / (1024**3), 2),
            "used_gb": round(
                (psutil.virtual_memory().total - psutil.virtual_memory().available) / (1024**3),
                2,
            ),
            "usage_percent": psutil.virtual_memory().percent,
        },
        "disk": {
            "total_gb": round(psutil.disk_usage('/').total / (1024**3), 2),
            "free_gb": round(psutil.disk_usage('/').free / (1024**3), 2),
            "used_gb": round(psutil.disk_usage('/').used / (1024**3), 2),
            "usage_percent": psutil.disk_usage('/').percent,
        },
        "boot_time": datetime.fromtimestamp(psutil.boot_time()).isoformat(),
        "uptime_seconds": int(time.time() - psutil.boot_time()),
    }


async def _check_database_health():
    """Check database connectivity and health.

    Returns:
        dict: Dictionary containing database health information with keys:
            - postgresql: Dictionary with database status, version, connection info, etc.
    """
    db_info = {}
    try:
        # Check PostgreSQL connection
        from src.db.postgresql.postgresql import postgresql_obj__xperi_db

        # Execute a simple query to check connection
        db_query = "SELECT version(), current_timestamp, current_database()"
        db_result = await asyncio.to_thread(
            lambda: postgresql_obj__xperi_db.execute_query(db_query)
        )

        if db_result is not None and not db_result.empty:
            db_info["postgresql"] = {
                "status": "healthy",
                "version": db_result.iloc[0, 0] if db_result.shape[1] > 0 else "Unknown",
                "current_time": (
                    str(db_result.iloc[0, 1]) if db_result.shape[1] > 1 else "Unknown"
                ),
                "database": db_result.iloc[0, 2] if db_result.shape[1] > 2 else "Unknown",
                "connection_info": {
                    "host": postgresql_obj__xperi_db.instance_connection_name,
                    "database": postgresql_obj__xperi_db.db_name,
                },
            }
        else:
            db_info["postgresql"] = {
                "status": "error",
                "error": "Database query returned no results",
            }
    except (ImportError, OperationalError, ValueError, RuntimeError) as e:
        db_info["postgresql"] = {"status": "error", "error": str(e)}

    return db_info


def _check_network_health():
    """Check network connectivity.

    Returns:
        dict: Dictionary containing network health information with keys:
            - internet_connectivity: Dictionary with status and DNS server used
            - status: Error status (only present if an error occurred)
            - error: Error message (only present if an error occurred)
    """
    network_info = {}
    try:
        # Check internet connectivity by pinging common DNS servers
        dns_servers = ["8.8.8.8", "1.1.1.1"]  # Google DNS and Cloudflare DNS
        for dns in dns_servers:
            try:
                socket.create_connection((dns, 53), timeout=3)
                network_info["internet_connectivity"] = {
                    "status": "healthy",
                    "checked_with": dns,
                }
                break
            except (socket.timeout, socket.error):
                continue
        else:
            network_info["internet_connectivity"] = {
                "status": "error",
                "error": "Failed to connect to DNS servers",
            }
    except (socket.error, OSError) as e:
        network_info["status"] = "error"
        network_info["error"] = str(e)

    return network_info


def _determine_component_status(system_info):
    """Determine status of system components based on usage metrics.

    Args:
        system_info (dict): Dictionary containing system information data

    Returns:
        tuple: A tuple containing:
            - system_info (dict): Updated system_info dictionary with status fields added
            - memory_status (str): Status of memory ("healthy", "warning", or "critical")
            - cpu_status (str): Status of CPU ("healthy", "warning", or "critical")
            - disk_status (str): Status of disk ("healthy", "warning", or "critical")
            - memory_usage (float): Memory usage percentage
            - cpu_usage (float): CPU usage percentage
            - disk_usage (float): Disk usage percentage
    """
    # Memory status
    memory_usage = system_info.get("memory", {}).get("usage_percent", 0)
    if memory_usage < 70:
        memory_status = "healthy"
    elif memory_usage < 85:
        memory_status = "warning"
    else:
        memory_status = "critical"

    # CPU status
    cpu_usage = system_info.get("cpu", {}).get("usage_percent", 0)
    if cpu_usage < 70:
        cpu_status = "healthy"
    elif cpu_usage < 90:
        cpu_status = "warning"
    else:
        cpu_status = "critical"

    # Disk status
    disk_usage = system_info.get("disk", {}).get("usage_percent", 0)
    if disk_usage < 70:
        disk_status = "healthy"
    elif disk_usage < 85:
        disk_status = "warning"
    else:
        disk_status = "critical"

    # Add status details to system_info
    system_info["memory_status"] = memory_status
    system_info["disk_status"] = disk_status
    system_info["cpu_status"] = cpu_status

    return system_info, memory_status, cpu_status, disk_status, memory_usage, cpu_usage, disk_usage


def _check_services_health():
    """Check health of application services.

    Returns:
        dict: Dictionary containing service health information with keys:
            - worker: Dictionary with service status and PID (if running)
            - status: Error status (only present if an error occurred)
            - error: Error message (only present if an error occurred)
    """
    services_info = {}
    try:
        # Example: Check if a worker process is running
        worker_running = False
        for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
            if 'run_worker.py' in ' '.join(proc.info['cmdline'] or []):
                worker_running = True
                services_info["worker"] = {"status": "healthy", "pid": proc.info['pid']}
                break

        if not worker_running and os.path.exists('run_worker.py'):
            services_info["worker"] = {
                "status": "error",
                "error": "Worker process not running",
            }
    except (psutil.Error, OSError) as e:
        services_info["status"] = "error"
        services_info["error"] = str(e)

    return services_info


def _get_version_info():
    """Get application version information.

    Returns:
        dict: Dictionary containing version information with keys:
            - version: Application version string (only present if version file exists)
    """
    version_info = {}
    try:
        if os.path.exists('src/devops/scripts/.version'):
            with open('src/devops/scripts/.version', 'r') as f:
                version = f.read().strip()
                version_info["version"] = version
    except (OSError, IOError):
        pass

    return version_info


def _determine_overall_status(memory_status, cpu_status, disk_status, db_status, network_status):
    """Determine overall system status based on component statuses.

    Args:
        memory_status (str): Status of memory ("healthy", "warning", or "critical")
        cpu_status (str): Status of CPU ("healthy", "warning", or "critical")
        disk_status (str): Status of disk ("healthy", "warning", or "critical")
        db_status (str): Status of database ("healthy" or "error")
        network_status (str): Status of network ("healthy" or "error")

    Returns:
        str: Overall system status ("healthy", "degraded", or "critical")
    """
    # Determine overall status with more granularity
    if (
        memory_status == "critical"
        or disk_status == "critical"
        or cpu_status == "critical"
        or db_status == "error"
        or network_status == "error"
    ):
        overall_status = "critical"
    elif (
        memory_status == "warning"
        or disk_status == "warning"
        or cpu_status == "warning"
        or db_status != "healthy"
    ):
        overall_status = "degraded"
    else:
        overall_status = "healthy"

    return overall_status


def _get_memory_status_info(memory_status, memory_usage):
    """Get memory status reasons and recommendations.

    Args:
        memory_status (str): Status of memory ("healthy", "warning", or "critical")
        memory_usage (float): Memory usage percentage

    Returns:
        tuple: A tuple containing:
            - status_reason (str or None): Reason for memory status if not healthy
            - recommendation (str or None): Recommendation for memory if not healthy
    """
    status_reason = None
    recommendation = None

    if memory_status != "healthy":
        status_reason = f"Memory usage at {memory_usage}%"
        if memory_status == "warning":
            recommendation = "Consider closing unnecessary applications to free up memory"
        elif memory_status == "critical":
            recommendation = (
                "Urgent: Free up memory by stopping non-essential services or add more RAM"
            )

    return status_reason, recommendation


def _get_disk_status_info(disk_status, disk_usage):
    """Get disk status reasons and recommendations.

    Args:
        disk_status (str): Status of disk ("healthy", "warning", or "critical")
        disk_usage (float): Disk usage percentage

    Returns:
        tuple: A tuple containing:
            - status_reason (str or None): Reason for disk status if not healthy
            - recommendation (str or None): Recommendation for disk if not healthy
    """
    status_reason = None
    recommendation = None

    if disk_status != "healthy":
        status_reason = f"Disk usage at {disk_usage}%"
        if disk_status == "warning":
            recommendation = "Clean up disk space by removing temporary files or logs"
        elif disk_status == "critical":
            recommendation = "Urgent: Free up disk space or add more storage capacity"

    return status_reason, recommendation


def _get_cpu_status_info(cpu_status, cpu_usage):
    """Get CPU status reasons and recommendations.

    Args:
        cpu_status (str): Status of CPU ("healthy", "warning", or "critical")
        cpu_usage (float): CPU usage percentage

    Returns:
        tuple: A tuple containing:
            - status_reason (str or None): Reason for CPU status if not healthy
            - recommendation (str or None): Recommendation for CPU if not healthy
    """
    status_reason = None
    recommendation = None

    if cpu_status != "healthy":
        status_reason = f"CPU usage at {cpu_usage}%"
        if cpu_status == "warning":
            recommendation = "Check for resource-intensive processes that can be optimized"
        elif cpu_status == "critical":
            recommendation = (
                "Urgent: Identify and terminate CPU-intensive processes or scale up CPU resources"
            )

    return status_reason, recommendation


def _generate_status_reasons(
    memory_status,
    cpu_status,
    disk_status,
    db_status,
    network_status,
    memory_usage,
    cpu_usage,
    disk_usage,
):
    """Generate status reasons and recommendations based on component statuses.

    Args:
        memory_status (str): Status of memory ("healthy", "warning", or "critical")
        cpu_status (str): Status of CPU ("healthy", "warning", or "critical")
        disk_status (str): Status of disk ("healthy", "warning", or "critical")
        db_status (str): Status of database ("healthy" or "error")
        network_status (str): Status of network ("healthy" or "error")
        memory_usage (float): Memory usage percentage
        cpu_usage (float): CPU usage percentage
        disk_usage (float): Disk usage percentage

    Returns:
        tuple: A tuple containing:
            - status_reasons (list): List of status reasons for unhealthy components
            - recommendations (list): List of recommendations for unhealthy components
    """
    status_reasons = []
    recommendations = []

    # Get memory status info
    memory_reason, memory_recommendation = _get_memory_status_info(memory_status, memory_usage)
    if memory_reason:
        status_reasons.append(memory_reason)
    if memory_recommendation:
        recommendations.append(memory_recommendation)

    # Get disk status info
    disk_reason, disk_recommendation = _get_disk_status_info(disk_status, disk_usage)
    if disk_reason:
        status_reasons.append(disk_reason)
    if disk_recommendation:
        recommendations.append(disk_recommendation)

    # Get CPU status info
    cpu_reason, cpu_recommendation = _get_cpu_status_info(cpu_status, cpu_usage)
    if cpu_reason:
        status_reasons.append(cpu_reason)
    if cpu_recommendation:
        recommendations.append(cpu_recommendation)

    # Add database status info
    if db_status != "healthy":
        status_reasons.append("Database connection issues")
        recommendations.append("Check database server status and connection parameters")

    # Add network status info
    if network_status != "healthy":
        status_reasons.append("Network connectivity issues")
        recommendations.append("Verify network configuration and DNS server availability")

    return status_reasons, recommendations


def _generate_health_remarks(
    system_info, db_info, db_status, network_info, network_status, services_info, version_info
):
    """Generate detailed remarks about system health.

    Args:
        system_info (dict): Dictionary containing system information
        db_info (dict): Dictionary containing database health information
        db_status (str): Status of database ("healthy" or "error")
        network_info (dict): Dictionary containing network health information
        network_status (str): Status of network ("healthy" or "error")
        services_info (dict): Dictionary containing service health information
        version_info (dict): Dictionary containing application version information

    Returns:
        list: List of human-readable remarks about system health
    """
    remarks = []

    # Add general system health remarks
    platform_info = f"{system_info['platform']} {system_info['platform_version']}"
    python_ver = system_info['python_version']
    remarks.append(f"System running on {platform_info} with Python {python_ver}")
    remarks.append(f"Host: {system_info['hostname']}")
    uptime_days = system_info['uptime_seconds'] // 86400
    uptime_hours = (system_info['uptime_seconds'] % 86400) // 3600
    remarks.append(f"System uptime: {uptime_days} days, {uptime_hours} hours")

    # Add CPU remarks
    cpu_count = system_info.get("cpu", {}).get("count", 0)
    cpu_usage = system_info.get("cpu", {}).get("usage_percent", 0)
    remarks.append(f"CPU: {cpu_count} cores at {cpu_usage}% utilization")

    # Add memory remarks
    mem_total = system_info.get("memory", {}).get("total_gb", 0)
    mem_used = system_info.get("memory", {}).get("used_gb", 0)
    mem_usage = system_info.get("memory", {}).get("usage_percent", 0)
    remarks.append(f"Memory: {mem_used:.2f}GB used of {mem_total:.2f}GB total ({mem_usage}%)")

    # Add disk remarks
    disk_total = system_info.get("disk", {}).get("total_gb", 0)
    disk_free = system_info.get("disk", {}).get("free_gb", 0)
    disk_usage = system_info.get("disk", {}).get("usage_percent", 0)
    remarks.append(
        f"Disk: {disk_free:.2f}GB free of {disk_total:.2f}GB total ({disk_usage}% used)"
    )

    # Add database remarks
    if db_status == "healthy":
        db_version = db_info.get("postgresql", {}).get("version", "Unknown")
        db_name = db_info.get("postgresql", {}).get("database", "Unknown")
        remarks.append(f"Database: Connected to {db_name} ({db_version})")
    else:
        db_error = db_info.get("postgresql", {}).get("error", "Unknown error")
        remarks.append(f"Database: Connection issue - {db_error}")

    # Add network remarks
    if network_status == "healthy":
        dns_server = network_info.get("internet_connectivity", {}).get("checked_with", "Unknown")
        remarks.append(f"Network: Internet connectivity confirmed via DNS server {dns_server}")
    else:
        remarks.append("Network: Internet connectivity issues detected")

    # Add service remarks
    if "worker" in services_info:
        if services_info["worker"].get("status") == "healthy":
            worker_pid = services_info["worker"].get("pid", "Unknown")
            remarks.append(f"Worker service: Running (PID: {worker_pid})")
        else:
            remarks.append("Worker service: Not running")

    # Add version remarks
    if version_info.get("version"):
        remarks.append(f"Application version: {version_info['version']}")

    return remarks


@type_check(request=Request)
async def get_health_status(request: Request) -> CustomJSONResponse:
    """
    Get the health status of the running environment.

    This endpoint provides comprehensive health information about the application,
    including system details, AWS services (if running in AWS), EC2 instance details,
    and database connectivity.

    Args:
        request (Request): The FastAPI request object

    Returns:
        CustomJSONResponse: JSON response containing health status information
    """
    try:
        logger.log_agnostic(level="INFO", message="Checking system health status...")

        # Get system information
        system_info = _get_system_info()

        # Check database health
        db_info = await _check_database_health()
        db_status = db_info.get("postgresql", {}).get("status", "unknown")

        # Check network health
        network_info = _check_network_health()
        network_status = "healthy"
        if network_info.get("internet_connectivity", {}).get("status") != "healthy":
            network_status = "error"

        # Add network status to system_info
        system_info["network_status"] = network_status

        # Determine component status
        (
            system_info,
            memory_status,
            cpu_status,
            disk_status,
            memory_usage,
            cpu_usage,
            disk_usage,
        ) = _determine_component_status(system_info)

        # Determine overall status
        overall_status = _determine_overall_status(
            memory_status, cpu_status, disk_status, db_status, network_status
        )

        # Generate status reasons and recommendations
        status_reasons, recommendations = _generate_status_reasons(
            memory_status,
            cpu_status,
            disk_status,
            db_status,
            network_status,
            memory_usage,
            cpu_usage,
            disk_usage,
        )

        # Check services health
        services_info = _check_services_health()

        # Get version info
        version_info = _get_version_info()

        # Generate health remarks
        remarks = _generate_health_remarks(
            system_info,
            db_info,
            db_status,
            network_info,
            network_status,
            services_info,
            version_info,
        )

        # Compile the complete health status with more details for dashboard
        health_status = {
            "status": overall_status,
            "timestamp": datetime.now().isoformat(),
            "status_reasons": status_reasons if status_reasons else ["All systems operational"],
            "recommendations": recommendations if recommendations else ["No action needed"],
            "remarks": remarks,
            "server": system_info,
            "database": db_info,
            "services": services_info,
            "version": version_info,
        }
        logger.log_agnostic(
            level="INFO", message=f"Health check completed with status: {health_status['status']}"
        )

        return CustomJSONResponse(health_status)

    except (OSError, ValueError, RuntimeError) as e:
        traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
        error_msg = str(e)
        logger.log_agnostic(
            level="ERROR",
            message=f"Error checking health status: {error_msg}",
            extra_fields={
                "error": error_msg,
                "traceback": traceback_json,
            },
        )
        raise OperationalError(f"Failed to check health status: {error_msg}") from e


# Alias for backward compatibility with main.py import
health_check = get_health_status
