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
    items: List[ImageInfoResponse] = await svc.get_image_info(providerName, user)
    payload = [item.model_dump(by_alias=True) for item in items]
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
    result = await svc.save_cropped_images_info(
        request_items, content_root="", domain=domain
    )
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.get("/GetCroppedImageInfo", response_class=CustomJSONResponse) #unnecessary api
async def get_cropped_image_info(
    programId: int, user: int, svc: ImageService = Depends(get_image_service)
) -> CustomJSONResponse:
    """Get cropped image info for a program."""

    items: List[CropedImageInfoResponse] = await svc.get_cropped_image_info(programId, user)
    payload = [item.model_dump(by_alias=True) for item in items]
    return CustomJSONResponse(ResponseModel(data=payload).model_dump())


@router.get("/DeleteCroppedImageInfo", response_class=CustomJSONResponse)
async def delete_cropped_image_info(
    programId: int, id: int, imageid: int, svc: ImageService = Depends(get_image_service)
) -> CustomJSONResponse:
    """Delete a cropped image info record."""

    result = await svc.delete_cropped_image_info(programId, id, imageid)
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.get("/UpdateStatus", response_class=CustomJSONResponse)
async def update_status(
    programId: int, status: int, currentState: int, svc: ImageService = Depends(get_image_service)
) -> CustomJSONResponse:
    """Update overall status/current state of an image in programimage table."""

    result = await svc.update_status(programId, status, currentState)
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.get("/UpdateUserLockStatus", response_class=CustomJSONResponse)
async def update_user_lock_status(userId: int, svc: ImageService = Depends(get_image_service)) -> CustomJSONResponse:
    """Update user lock status."""

    result = await svc.update_user_lock_status(userId)
    return CustomJSONResponse(ResponseModel(data=result).model_dump())


@router.post("/UpdateCroppedImageInfo", response_class=CustomJSONResponse)
async def update_cropped_image_info(
    request_items: List[UpdateCroppedImageInfoRequest],
    svc: ImageService = Depends(get_image_service),
) -> CustomJSONResponse:
    """Bulk update cropped image info entries."""

    result = await svc.update_cropped_image_info(request_items)
    return CustomJSONResponse(ResponseModel(data=result).model_dump())
