"""API endpoints for triggering the SmartCrop batch export job."""

from __future__ import annotations

from fastapi import APIRouter

from src.core.log import logger

from ..core.batch_process import BatchProcess

router = APIRouter(prefix="/filewatcher/batch", tags=["SmartCrop Batch Job"])


@router.post("/run")
async def run_batch_job() -> dict:
    """Generate and deliver the SmartCrop manifest.

    Returns:
        dict: Status payload describing the batch execution outcome.
    """
    process = BatchProcess()
    result = await process.run()
    logger.log_agnostic("INFO", f"Batch job API completed with status {result.get('status')}")
    return result
