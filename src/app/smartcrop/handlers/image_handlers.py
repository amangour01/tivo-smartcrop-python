"""Image endpoints for SmartCrop.

Mirrors .NET ImageController endpoints using FastAPI APIRouter.
Handlers call ImageService from the core layer.
"""

from __future__ import annotations

from typing import List
from fastapi import APIRouter, Depends, Request

from src.app.smartcrop.common.models import (
    CropedImageInfoResponse,
    ImageInfoResponse,
    ResponseModel,
    SavedCropedImagesInfoRequest,
    UpdateCroppedImageInfoRequest,
)
from src.app.smartcrop.core.services import ImageService
from src.common.responses import CustomJSONResponse
from src.core.log import logger

router = APIRouter(prefix="/image", tags=["Image"])


def get_image_service() -> ImageService:
    """Dependency provider for ImageService."""

    return ImageService()


@router.get("/GetImageInfo", response_class=CustomJSONResponse)
async def get_image_info(
    providerName: str, user: int, svc: ImageService = Depends(get_image_service)
) -> CustomJSONResponse:
    """Get image info for a provider.

    Args:
        providerName: Provider filter (supports encoded ampersands)
        user: Requesting user id
        svc: Injected service

    Returns:
        CustomJSONResponse with list of ImageInfoResponse
    """

    # if providerName and "�,�" in providerName:
    #     providerName = providerName.replace("�,�", "&")
    logger.log_agnostic(
        level="INFO",
        message=(
            "Received GetImageInfo request | "
            f"provider={providerName}, user_id={user}"
        ),
    )
    try:
        items: List[ImageInfoResponse] = await svc.get_image_info(providerName, user)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "GetImageInfo failed | "
                f"provider={providerName}, user_id={user}, error={exc}"
            ),
        )
        raise
    payload = [item.model_dump(by_alias=True) for item in items]
    logger.log_agnostic(
        level="INFO",
        message=(
            "GetImageInfo completed | "
            f"provider={providerName}, count={len(payload)}"
        ),
    )
    return CustomJSONResponse(ResponseModel(data=payload).model_dump())


@router.post("/SaveCropedImages", response_class=CustomJSONResponse)
async def save_cropped_images(
    request_items: List[SavedCropedImagesInfoRequest],
    request: Request,
    svc: ImageService = Depends(get_image_service),
) -> CustomJSONResponse:
    """Save cropped images metadata/content.

    Args:
        request_items: Items to save
        request: HTTP request for domain construction
        svc: Injected service
    """

    http_req = request
    domain = f"{http_req.url.scheme}://{http_req.url.netloc}"
    logger.log_agnostic(
        level="INFO",
        message=(
            "Received SaveCropedImages request | "
            f"item_count={len(request_items)}, domain={domain}"
        ),
    )
    try:
        result = await svc.save_cropped_images_info(
            request_items, content_root="", domain=domain
        )
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "SaveCropedImages failed | "
                f"item_count={len(request_items)}, domain={domain}, error={exc}"
            ),
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"SaveCropedImages completed | item_count={len(request_items)}",
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.get("/GetCroppedImageInfo", response_class=CustomJSONResponse) #unnecessary api
async def get_cropped_image_info(
    programId: int, user: int, svc: ImageService = Depends(get_image_service)
) -> CustomJSONResponse:
    """Get cropped image info for a program."""

    logger.log_agnostic(
        level="INFO",
        message=(
            "Received GetCroppedImageInfo request | "
            f"program_id={programId}, user_id={user}"
        ),
    )
    try:
        items: List[CropedImageInfoResponse] = await svc.get_cropped_image_info(programId, user)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "GetCroppedImageInfo failed | "
                f"program_id={programId}, user_id={user}, error={exc}"
            ),
        )
        raise
    payload = [item.model_dump(by_alias=True) for item in items]
    logger.log_agnostic(
        level="INFO",
        message=(
            "GetCroppedImageInfo completed | "
            f"program_id={programId}, count={len(payload)}"
        ),
    )
    return CustomJSONResponse(ResponseModel(data=payload).model_dump())


@router.get("/DeleteCroppedImageInfo", response_class=CustomJSONResponse)
async def delete_cropped_image_info(
    programId: int, id: int, imageid: int, svc: ImageService = Depends(get_image_service)
) -> CustomJSONResponse:
    """Delete a cropped image info record."""

    logger.log_agnostic(
        level="INFO",
        message=(
            "Received DeleteCroppedImageInfo request | "
            f"program_id={programId}, aspect_id={id}, image_id={imageid}"
        ),
    )
    try:
        result = await svc.delete_cropped_image_info(programId, id, imageid)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "DeleteCroppedImageInfo failed | "
                f"program_id={programId}, aspect_id={id}, image_id={imageid}, error={exc}"
            ),
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=(
            "DeleteCroppedImageInfo completed | "
            f"program_id={programId}, aspect_id={id}, image_id={imageid}"
        ),
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.get("/UpdateStatus", response_class=CustomJSONResponse)
async def update_status(
    programId: int, status: int, currentState: int, svc: ImageService = Depends(get_image_service)
) -> CustomJSONResponse:
    """Update overall status/current state of an image in programimage table."""

    logger.log_agnostic(
        level="INFO",
        message=(
            "Received UpdateStatus request | "
            f"program_id={programId}, status={status}, current_state={currentState}"
        ),
    )
    try:
        result = await svc.update_status(programId, status, currentState)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "UpdateStatus failed | "
                f"program_id={programId}, status={status}, current_state={currentState}, error={exc}"
            ),
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=(
            "UpdateStatus completed | "
            f"program_id={programId}, status={status}, current_state={currentState}"
        ),
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.get("/UpdateUserLockStatus", response_class=CustomJSONResponse)
async def update_user_lock_status(userId: int, svc: ImageService = Depends(get_image_service)) -> CustomJSONResponse:
    """Update user lock status."""

    logger.log_agnostic(
        level="INFO",
        message=f"Received UpdateUserLockStatus request | user_id={userId}",
    )
    try:
        result = await svc.update_user_lock_status(userId)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=f"UpdateUserLockStatus failed | user_id={userId}, error={exc}",
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"UpdateUserLockStatus completed | user_id={userId}",
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/UpdateCroppedImageInfo", response_class=CustomJSONResponse)
async def update_cropped_image_info(
    request_items: List[UpdateCroppedImageInfoRequest],
    svc: ImageService = Depends(get_image_service),
) -> CustomJSONResponse:
    """Bulk update cropped image info entries."""

    logger.log_agnostic(
        level="INFO",
        message=f"Received UpdateCroppedImageInfo request | item_count={len(request_items)}",
    )
    try:
        result = await svc.update_cropped_image_info(request_items)
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "UpdateCroppedImageInfo failed | "
                f"item_count={len(request_items)}, error={exc}"
            ),
        )
        raise
    logger.log_agnostic(
        level="INFO",
        message=f"UpdateCroppedImageInfo completed | item_count={len(request_items)}",
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())
