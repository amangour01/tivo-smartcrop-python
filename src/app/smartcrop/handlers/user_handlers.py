"""User endpoints for SmartCrop.

Mirrors .NET UserController endpoints.
"""

from __future__ import annotations

from typing import List
from fastapi import APIRouter, Depends

from src.app.smartcrop.common.models import Login, ResponseModel, User
from src.app.smartcrop.core.services import UserService
from src.common.responses import CustomJSONResponse
from src.core.log import logger

router = APIRouter(prefix="/user", tags=["User"])


def get_user_service() -> UserService:
    """Dependency provider for UserService."""

    return UserService()


@router.post("/Register", response_class=CustomJSONResponse)
async def register(user: User, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Register a new user."""

    payload = user.model_dump(exclude_none=True)
    logger.log_agnostic(
        level="INFO",
        message=(
            "Received user registration request | "
            f"user_name={payload.get('user_name')}, email={payload.get('email')}"
        ),
    )
    try:
        result = await svc.register_async(payload)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "User registration failed | "
                f"user_name={payload.get('user_name')}, email={payload.get('email')}, error={exc}"
            ),
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=(
            "User registration succeeded | "
            f"user_name={payload.get('user_name')}, email={payload.get('email')}"
        ),
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Update", response_class=CustomJSONResponse)
async def update(user: User, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Update user profile."""

    payload = user.model_dump(exclude_none=True)
    logger.log_agnostic(
        level="INFO",
        message=(
            "Received user update request | "
            f"user_name={payload.get('user_name')}, email={payload.get('email')}"
        ),
    )
    try:
        result = await svc.update_async(payload)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "User update failed | "
                f"user_name={payload.get('user_name')}, email={payload.get('email')}, error={exc}"
            ),
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=(
            "User update succeeded | "
            f"user_name={payload.get('user_name')}, email={payload.get('email')}"
        ),
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/UpdatePassword", response_class=CustomJSONResponse)
async def update_password(user: User, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Update password for user."""

    payload = user.model_dump(exclude_none=True)
    logger.log_agnostic(
        level="INFO",
        message=(
            "Received user password update request | "
            f"user_name={payload.get('user_name')}, email={payload.get('email')}"
        ),
    )
    try:
        result = await svc.update_password_async(payload)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "User password update failed | "
                f"user_name={payload.get('user_name')}, email={payload.get('email')}, error={exc}"
            ),
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=(
            "User password update succeeded | "
            f"user_name={payload.get('user_name')}, email={payload.get('email')}"
        ),
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/Login", response_class=CustomJSONResponse)
async def login(login: Login, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Login and return basic user info."""

    credentials = login.model_dump()
    logger.log_agnostic(
        level="INFO",
        message=f"Received login request | email={credentials.get('email')}",
    )
    try:
        user_info = await svc.get_user_info_async(credentials)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"Login request failed | email={credentials.get('email')}, error={exc}",
        )
        raise
    if not user_info:
        # Align with .NET which returns 401; here we wrap a failure
        logger.log_agnostic(
            level="INFO",
            message=f"Login request unauthorized | email={credentials.get('email')}",
        )
        return CustomJSONResponse(ResponseModel(success=False, message="Unauthorized").model_dump())
    logger.log_agnostic(
        level="INFO",
        message=f"Login request succeeded | email={credentials.get('email')}",
    )
    return CustomJSONResponse(ResponseModel(data=user_info).model_dump())


@router.post("/UserRoleDetails", response_class=CustomJSONResponse)
async def user_role_details(EmailID: str, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Get user role details by email ID."""

    logger.log_agnostic(
        level="INFO",
        message=f"Received user role details request | email={EmailID}",
    )
    try:
        data = await svc.get_user_role_details(EmailID)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"User role details request failed | email={EmailID}, error={exc}",
        )
        raise
    if not data:
        logger.log_agnostic(
            level="INFO",
            message=f"User role details unauthorized | email={EmailID}",
        )
        return CustomJSONResponse(ResponseModel(success=False, message="Unauthorized").model_dump())
    logger.log_agnostic(
        level="INFO",
        message=f"User role details request succeeded | email={EmailID}",
    )
    return CustomJSONResponse(ResponseModel(data=data).model_dump())


@router.get("/UserList", response_class=CustomJSONResponse)
async def user_list(svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """List all users."""

    logger.log_agnostic(level="INFO", message="Received user list request")
    try:
        users: List[dict] = await svc.get_all_async()
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"User list retrieval failed | error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"User list retrieval succeeded | count={len(users)}",
    )
    return CustomJSONResponse(ResponseModel(data=users).model_dump())


@router.post("/Delete", response_class=CustomJSONResponse)
async def delete_user(user: User, svc: UserService = Depends(get_user_service)) -> CustomJSONResponse:
    """Delete (soft) a user by username."""

    logger.log_agnostic(
        level="INFO",
        message=f"Received user delete request | user_name={user.user_name}",
    )
    try:
        result = await svc.delete_async(user.user_name or "")
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"User delete failed | user_name={user.user_name}, error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"User delete succeeded | user_name={user.user_name}",
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())
