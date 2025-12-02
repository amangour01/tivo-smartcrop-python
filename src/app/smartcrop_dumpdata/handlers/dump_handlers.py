"""API endpoints for triggering SmartCrop dump data exports."""

from __future__ import annotations

from fastapi import APIRouter, Query

from src.app.smartcrop_dumpdata.core.export_service import DumpDataService
from src.common.responses import CustomJSONResponse
from src.core.log import logger

router = APIRouter(prefix="/dumpdata", tags=["SmartCrop Dump Data"])


@router.post("/run", response_class=CustomJSONResponse)
async def run_dump(date_range: int = Query(1, ge=1, le=30)) -> CustomJSONResponse:
    """Trigger the dump data export workflow and return tracking information."""

    logger.log_agnostic("INFO", f"Dump export requested | date_range={date_range}")
    service = DumpDataService()
    try:
        # Delegate to the service which returns a structured tracking payload.
        response = await service.run(date_range=date_range)
    except Exception as exc:  # noqa: BLE001
        message = f"Dump export failed: {exc}"
        logger.log_agnostic("ERROR", message)
        return CustomJSONResponse(
            {"status": "error", "message": message, "data": {}},
            status_code=500,
        )

    if response.get("status") == "error":
        logger.log_agnostic("ERROR", f"Dump export completed with errors: {response.get('message')}")
        return CustomJSONResponse(response, status_code=500)

    logger.log_agnostic("INFO", "Dump export completed successfully.")
    return CustomJSONResponse(response)
