"""API endpoints for triggering SmartCrop dump data exports."""

from __future__ import annotations

from fastapi import APIRouter, Query

from src.app.smartcrop_dumpdata.core.export_service import DumpDataService
from src.common.responses import CustomJSONResponse

router = APIRouter(prefix="/dumpdata", tags=["SmartCrop Dump Data"])


@router.post("/run", response_class=CustomJSONResponse)
async def run_dump(date_range: int = Query(1, ge=1, le=30)) -> CustomJSONResponse:
    """Trigger the dump data export workflow.

    Args:
        date_range: Number of days captured by the summary/audit functions.

    Returns:
        Execution summary containing generated filenames.
    """

    service = DumpDataService()
    summary = await service.run(date_range=date_range)
    return CustomJSONResponse(summary)
