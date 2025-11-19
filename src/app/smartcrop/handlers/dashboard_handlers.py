"""Dashboard endpoints for SmartCrop.

Mirrors .NET DashboardController endpoints.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.app.smartcrop.common.models import Providers, ResponseModel
from src.app.smartcrop.core.services import DashboardService
from src.common.responses import CustomJSONResponse

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


def get_dashboard_service() -> DashboardService:
    """Dependency provider for DashboardService."""

    return DashboardService()


@router.get("/Totals", response_class=CustomJSONResponse)
async def totals(svc: DashboardService = Depends(get_dashboard_service)) -> CustomJSONResponse:
    """Get dashboard totals.

    Args:
        svc: Injected DashboardService

    Returns:
        CustomJSONResponse: Envelope with totals
    """

    data = await svc.get_totals()
    return CustomJSONResponse(ResponseModel(data=data.model_dump(by_alias=True)).model_dump())


@router.get("/ProviderList", response_class=CustomJSONResponse)
async def provider_list(
    pagenumber: int,
    pagesize: int,
    provider: str | None = None,
    svc: DashboardService = Depends(get_dashboard_service),
) -> CustomJSONResponse:
    """Get paginated provider list.

    Args:
        pagenumber: Page number (1-based)
        pagesize: Items per page
        provider: Optional filter
        svc: Injected DashboardService

    Returns:
        CustomJSONResponse: Paginated items with counts
    """

    if provider and "?" in provider:
        provider = provider.replace("?", "&")
    page = await svc.get_provider_list(pagenumber, pagesize, provider)
    return CustomJSONResponse(ResponseModel(data=page).model_dump())
