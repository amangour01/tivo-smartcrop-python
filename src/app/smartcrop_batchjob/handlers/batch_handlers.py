"""FastAPI handlers for executing the SmartCrop batch job."""

from __future__ import annotations

from fastapi import APIRouter

from src.app.smartcrop_batchjob.core.batch_runner import BatchJobRunner
from src.common.responses import CustomJSONResponse

router = APIRouter(prefix="/batchjob", tags=["SmartCrop Batch Job"])


@router.post("/run", response_class=CustomJSONResponse)
async def run_batch_job() -> CustomJSONResponse:
    """Trigger the SmartCrop batch job.

    Returns:
        CustomJSONResponse: Wrapper containing the execution summary.
    """

    runner = BatchJobRunner()
    summary = await runner.run()
    return CustomJSONResponse(summary)
