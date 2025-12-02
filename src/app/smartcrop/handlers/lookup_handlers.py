"""Lookup endpoints for SmartCrop.

Mirrors .NET LookupController endpoints for image types, languages, and reject reasons.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from src.common.responses import CustomJSONResponse
from src.app.smartcrop.core.services import LookupService
from src.core.log import logger

router = APIRouter(prefix="/lookup", tags=["Lookup"])


def get_lookup_service() -> LookupService:
    """Dependency provider for LookupService."""

    return LookupService()


@router.get("/GetImageTypeLookup", response_class=CustomJSONResponse)
async def get_image_type_lookup(
    svc: LookupService = Depends(get_lookup_service),
) -> CustomJSONResponse:
    """Return image type lookup list."""

    logger.log_agnostic(level="INFO", message="Received image type lookup request")
    try:
        items = await svc.get_image_type_lookup()
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Image type lookup retrieval failed | error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"Image type lookup retrieval succeeded | count={len(items)}",
    )
    return CustomJSONResponse({"items": items})


@router.get("/GetImageLanguageLookup", response_class=CustomJSONResponse)
async def get_image_language_lookup(
    svc: LookupService = Depends(get_lookup_service),
) -> CustomJSONResponse:
    """Return image language lookup list."""

    logger.log_agnostic(level="INFO", message="Received image language lookup request")
    try:
        items = await svc.get_image_language_lookup()
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Image language lookup retrieval failed | error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"Image language lookup retrieval succeeded | count={len(items)}",
    )
    return CustomJSONResponse({"items": items})


@router.get("/GetRejectReasonLookup", response_class=CustomJSONResponse)
async def get_reject_reason_lookup(
    svc: LookupService = Depends(get_lookup_service),
) -> CustomJSONResponse:
    """Return reject reason lookup list."""

    logger.log_agnostic(level="INFO", message="Received reject reason lookup request")
    try:
        items = await svc.get_reject_reason_lookup()
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Reject reason lookup retrieval failed | error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"Reject reason lookup retrieval succeeded | count={len(items)}",
    )
    return CustomJSONResponse({"items": items})
