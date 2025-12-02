"""FastAPI handlers for executing the SmartCrop batch job."""

from __future__ import annotations

from fastapi import APIRouter

from src.app.smartcrop_batchjob.core.batch_runner import BatchJobRunner
from src.common.responses import CustomJSONResponse
from src.core.log import logger

router = APIRouter(prefix="/batchjob", tags=["SmartCrop Batch Job"])


@router.post("/run", response_class=CustomJSONResponse)
async def run_batch_job() -> CustomJSONResponse:
    """Trigger the SmartCrop batch job.

    Returns:
        CustomJSONResponse: Wrapper containing the execution summary.
    """

    runner = BatchJobRunner()
    logger.log_agnostic(level="INFO", message="Received request to run SmartCrop batch job")
    try:
        summary = await runner.run()
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"SmartCrop batch job execution failed | error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"SmartCrop batch job execution completed | status={summary.get('status')}",
    )
    return CustomJSONResponse(summary)
