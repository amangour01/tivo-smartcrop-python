"""Rule endpoints for SmartCrop.

Mirrors .NET RuleController endpoints.
"""

from __future__ import annotations

from typing import Dict, List
from fastapi import APIRouter, Depends

from src.app.smartcrop.common.models import ResponseModel, Rule
from src.app.smartcrop.core.services import RuleService
from src.common.responses import CustomJSONResponse

router = APIRouter(prefix="/rule", tags=["Rule"])


def get_rule_service() -> RuleService:
    """Dependency provider for RuleService."""

    return RuleService()


@router.post("/Create", response_class=CustomJSONResponse)
async def create(rule: Dict, svc: RuleService = Depends(get_rule_service)) -> CustomJSONResponse:
    """Create a rule."""

    result = await svc.create(Rule(**rule))
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Delete", response_class=CustomJSONResponse)
async def delete(rule: Dict, svc: RuleService = Depends(get_rule_service)) -> CustomJSONResponse:
    """Delete a rule."""

    result = await svc.delete(Rule(**rule))
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Update", response_class=CustomJSONResponse)
async def update(rule: Dict, svc: RuleService = Depends(get_rule_service)) -> CustomJSONResponse:
    """Update a rule."""

    result = await svc.update(Rule(**rule))
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.get("/Get", response_class=CustomJSONResponse)
async def get_rules(svc: RuleService = Depends(get_rule_service)) -> CustomJSONResponse:
    """List rules."""

    items: List[Dict] = await svc.get()
    return CustomJSONResponse(ResponseModel(data=items).model_dump())
