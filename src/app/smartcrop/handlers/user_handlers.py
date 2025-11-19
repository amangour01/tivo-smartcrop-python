"""User endpoints for SmartCrop.

Mirrors .NET UserController endpoints.
"""

from __future__ import annotations

from typing import List
from fastapi import APIRouter, Depends

from src.app.smartcrop.common.models import Login, ResponseModel, User
from src.app.smartcrop.core.services import UserService
from src.common.responses import CustomJSONResponse

router = APIRouter(prefix="/user", tags=["User"])


def get_user_service() -> UserService:
    """Dependency provider for UserService."""

    return UserService()


@router.post("/Register", response_class=CustomJSONResponse)
async def register(user: User, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Register a new user."""

    result = await svc.register_async(user.model_dump(exclude_none=True))
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Update", response_class=CustomJSONResponse)
async def update(user: User, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Update user profile."""

    result = await svc.update_async(user.model_dump(exclude_none=True))
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/UpdatePassword", response_class=CustomJSONResponse)
async def update_password(user: User, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Update password for user."""

    result = await svc.update_password_async(user.model_dump(exclude_none=True))
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Login", response_class=CustomJSONResponse)
async def login(login: Login, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Login and return basic user info."""

    user_info = await svc.get_user_info_async(login.model_dump())
    if not user_info:
        # Align with .NET which returns 401; here we wrap a failure
        return CustomJSONResponse(ResponseModel(success=False, message="Unauthorized").model_dump())
    return CustomJSONResponse(ResponseModel(data=user_info).model_dump())


@router.post("/UserRoleDetails", response_class=CustomJSONResponse)
async def user_role_details(EmailID: str, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Get user role details by email ID."""

    data = await svc.get_user_role_details(EmailID)
    if not data:
        return CustomJSONResponse(ResponseModel(success=False, message="Unauthorized").model_dump())
    return CustomJSONResponse(ResponseModel(data=data).model_dump())


@router.get("/UserList", response_class=CustomJSONResponse)
async def user_list(svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """List all users."""

    users: List[dict] = await svc.get_all_async()
    return CustomJSONResponse(ResponseModel(data=users).model_dump())


@router.post("/Delete", response_class=CustomJSONResponse)
async def delete_user(user: User, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Delete (soft) a user by username."""

    result = await svc.delete_async(user.user_name or "")
    return CustomJSONResponse(ResponseModel(data=result).model_dump())

