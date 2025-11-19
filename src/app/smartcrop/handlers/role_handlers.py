"""Role endpoints for SmartCrop.

Mirrors .NET RoleController endpoints.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends

from src.app.smartcrop.common.models import QCdisable, ResponseModel, Role, RoleUpdateRequest
from src.app.smartcrop.core.services import RoleService
from src.common.responses import CustomJSONResponse

router = APIRouter(prefix="/role", tags=["Role"])


def get_role_service() -> RoleService:
    """Dependency provider for RoleService."""

    return RoleService()


@router.post("/Create", response_class=CustomJSONResponse)
async def create(role: Role, svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """Create a role."""

    result = await svc.create(role.role)
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Delete", response_class=CustomJSONResponse)
async def delete(role: Role, svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """Delete a role by name."""

    result = await svc.delete(role.role)
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Update", response_class=CustomJSONResponse)
async def update(update: RoleUpdateRequest, svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """Rename a role."""

    result = await svc.update(update.existingRole, update.updatedRole)
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.get("/Get", response_class=CustomJSONResponse)
async def get_roles(svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """List roles."""

    roles = await svc.get()
    return CustomJSONResponse(ResponseModel(data=roles).model_dump())


@router.get("/QCdisable", response_class=CustomJSONResponse)
async def qc_disable(status: str, svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """Enable/disable QA role with safety checks."""

    data = await svc.qc_disable(status)
    return CustomJSONResponse(ResponseModel(data=QCdisable(**data).model_dump()).model_dump())


@router.get("/QCdisablestatus", response_class=CustomJSONResponse)
async def qc_disable_status(svc: RoleService = Depends(get_role_service)) -> CustomJSONResponse:
    """Get current QA disabled status."""

    status = await svc.qc_disable_status()
    return CustomJSONResponse(ResponseModel(data=status).model_dump())

