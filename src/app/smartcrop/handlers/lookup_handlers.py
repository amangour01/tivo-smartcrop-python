"""Lookup endpoints for SmartCrop.

Mirrors .NET LookupController endpoints for image types, languages, and reject reasons.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from src.common.responses import CustomJSONResponse
from src.app.smartcrop.core.services import LookupService

router = APIRouter(prefix="/lookup", tags=["Lookup"])


def get_lookup_service() -> LookupService:
    """Dependency provider for LookupService."""

    return LookupService()


@router.get("/GetImageTypeLookup", response_class=CustomJSONResponse)
async def get_image_type_lookup(
    svc: LookupService = Depends(get_lookup_service),
) -> CustomJSONResponse:
    """Return image type lookup list."""

    items = await svc.get_image_type_lookup()
    return CustomJSONResponse({"items": items})


@router.get("/GetImageLanguageLookup", response_class=CustomJSONResponse)
async def get_image_language_lookup(
    svc: LookupService = Depends(get_lookup_service),
) -> CustomJSONResponse:
    """Return image language lookup list."""

    items = await svc.get_image_language_lookup()
    return CustomJSONResponse({"items": items})


@router.get("/GetRejectReasonLookup", response_class=CustomJSONResponse)
async def get_reject_reason_lookup(
    svc: LookupService = Depends(get_lookup_service),
) -> CustomJSONResponse:
    """Return reject reason lookup list."""

    items = await svc.get_reject_reason_lookup()
    return CustomJSONResponse({"items": items})
