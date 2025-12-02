"""Role endpoints for SmartCrop.

Mirrors .NET RoleController endpoints.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.app.smartcrop.common.models import QCdisable, ResponseModel, Role, RoleUpdateRequest
from src.app.smartcrop.core.services import RoleService
from src.common.responses import CustomJSONResponse
from src.core.log import logger

router = APIRouter(prefix="/role", tags=["Role"])


def get_role_service() -> RoleService:
    """Dependency provider for RoleService."""

    return RoleService()


@router.post("/Create", response_class=CustomJSONResponse)
async def create(role: Role, svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """Create a role."""

    logger.log_agnostic(
        level="INFO",
        message=f"Received role create request | role={role.role}",
    )
    try:
        result = await svc.create(role.role)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Role create failed | role={role.role}, error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"Role create succeeded | role={role.role}",
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Delete", response_class=CustomJSONResponse)
async def delete(role: Role, svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """Delete a role by name."""

    logger.log_agnostic(
        level="INFO",
        message=f"Received role delete request | role={role.role}",
    )
    try:
        result = await svc.delete(role.role)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Role delete failed | role={role.role}, error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"Role delete succeeded | role={role.role}",
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Update", response_class=CustomJSONResponse)
async def update(update: RoleUpdateRequest, svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """Rename a role."""

    logger.log_agnostic(
        level="INFO",
        message=(
            "Received role update request | "
            f"existing_role={update.existingRole}, updated_role={update.updatedRole}"
        ),
    )
    try:
        result = await svc.update(update.existingRole, update.updatedRole)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "Role update failed | "
                f"existing_role={update.existingRole}, updated_role={update.updatedRole}, error={exc}"
            ),
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=(
            "Role update succeeded | "
            f"existing_role={update.existingRole}, updated_role={update.updatedRole}"
        ),
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.get("/Get", response_class=CustomJSONResponse)
async def get_roles(svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """List roles."""

    logger.log_agnostic(level="INFO", message="Received role list request")
    try:
        roles = await svc.get()
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Role list retrieval failed | error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"Role list retrieval succeeded | count={len(roles)}",
    )
    return CustomJSONResponse(ResponseModel(data=roles).model_dump())


@router.get("/QCdisable", response_class=CustomJSONResponse)
async def qc_disable(status: str, svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """Enable/disable QA role with safety checks."""

    logger.log_agnostic(
        level="INFO",
        message=f"Received QC disable request | status={status}",
    )
    try:
        data = await svc.qc_disable(status)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"QC disable request failed | status={status}, error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"QC disable request succeeded | status={status}",
    )
    return CustomJSONResponse(ResponseModel(data=QCdisable(**data).model_dump()).model_dump())


@router.get("/QCdisablestatus", response_class=CustomJSONResponse)
async def qc_disable_status(svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """Get current QA disabled status."""

    logger.log_agnostic(level="INFO", message="Received QC disable status request")
    try:
        status = await svc.qc_disable_status()
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"QC disable status retrieval failed | error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"QC disable status retrieval succeeded | status={status}",
    )
    return CustomJSONResponse(ResponseModel(data=status).model_dump())
