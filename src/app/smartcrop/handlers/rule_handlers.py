"""Rule endpoints for SmartCrop.

Mirrors .NET RuleController endpoints.
"""

from __future__ import annotations

from typing import Dict, List
from fastapi import APIRouter, Depends

from src.app.smartcrop.common.models import ResponseModel, Rule
from src.app.smartcrop.core.services import RuleService
from src.common.responses import CustomJSONResponse
from src.core.log import logger

router = APIRouter(prefix="/rule", tags=["Rule"])


def get_rule_service() -> RuleService:
    """Dependency provider for RuleService."""

    return RuleService()


@router.post("/Create", response_class=CustomJSONResponse)
async def create(rule: Dict, svc: RuleService = Depends(get_rule_service)) -> CustomJSONResponse:
    """Create a rule."""

    logger.log_agnostic(
        level="INFO",
        message=(
            "Received rule create request | "
            f"status={rule.get('status')}, percentage={rule.get('percentage')}"
        ),
    )
    try:
        result = await svc.create(Rule(**rule))
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "Rule create failed | "
                f"status={rule.get('status')}, percentage={rule.get('percentage')}, error={exc}"
            ),
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=(
            "Rule create succeeded | "
            f"status={rule.get('status')}, percentage={rule.get('percentage')}"
        ),
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Delete", response_class=CustomJSONResponse)
async def delete(rule: Dict, svc: RuleService = Depends(get_rule_service)) -> CustomJSONResponse:
    """Delete a rule."""

    logger.log_agnostic(
        level="INFO",
        message=f"Received rule delete request | rule_id={rule.get('id')}",
    )
    try:
        result = await svc.delete(Rule(**rule))
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Rule delete failed | rule_id={rule.get('id')}, error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"Rule delete succeeded | rule_id={rule.get('id')}",
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Update", response_class=CustomJSONResponse)
async def update(rule: Dict, svc: RuleService = Depends(get_rule_service)) -> CustomJSONResponse:
    """Update a rule."""

    logger.log_agnostic(
        level="INFO",
        message=f"Received rule update request | rule_id={rule.get('id')}",
    )
    try:
        result = await svc.update(Rule(**rule))
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Rule update failed | rule_id={rule.get('id')}, error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"Rule update succeeded | rule_id={rule.get('id')}",
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.get("/Get", response_class=CustomJSONResponse)
async def get_rules(svc: RuleService = Depends(get_rule_service)) -> CustomJSONResponse:
    """List rules."""

    logger.log_agnostic(level="INFO", message="Received rule list request")
    try:
        items: List[Dict] = await svc.get()
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Rule list retrieval failed | error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"Rule list retrieval succeeded | count={len(items)}",
    )
    return CustomJSONResponse(ResponseModel(data=items).model_dump())
