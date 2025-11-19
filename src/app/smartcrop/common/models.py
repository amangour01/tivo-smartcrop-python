"""Pydantic models mirroring .NET SmartCrop entity contracts.

This module defines request and response schemas that align with the legacy
.NET backend. Each model preserves the original property names via field
aliases so existing clients can keep using PascalCase payloads while Python
code interacts with idiomatic snake_case attributes.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field


class ResponseModel(BaseModel):
    """Generic response wrapper to mirror .NET Response<T>.

    Args:
        data: Payload content
        message: Optional human-friendly message
        success: Operation status flag

    Returns:
        Structured API response envelope
    """

    data: Optional[object] = Field(default=None, alias="data")
    message: Optional[str] = Field(default=None, alias="message")
    success: bool = Field(default=True, alias="success")

    model_config = ConfigDict(populate_by_name=True)


class ImageInfoResponse(BaseModel):
    """Image information item returned by GetImageInfo.

    Fields mirror Xperi.SmartCrop.Entities.Models.ImageInfoResponse
    """

    id: int = Field(alias="Id")
    provider: str = Field(alias="Provider")
    provider_id: int = Field(alias="ProviderId")
    program_id: int = Field(alias="ProgramId")
    programme_title: str = Field(alias="ProgrammeTitle")
    programme_type: str = Field(alias="ProgrammeType")
    image_url: str = Field(alias="ImageUrl")
    image_type_id: int = Field(alias="ImageTypeId")
    image_language: int = Field(alias="ImageLanguage")
    status: int = Field(alias="Status")
    rights_id: int = Field(alias="RightsId")
    rights_name: Optional[str] = Field(default=None, alias="RightsName")
    current_state: int = Field(alias="CurrentState")
    previous_state: int = Field(alias="PreviousState")
    base64_image: Optional[str] = Field(default=None, alias="Base64Image")
    source_id: int = Field(alias="SourceId")
    source_name: Optional[str] = Field(default=None, alias="SourceName")

    model_config = ConfigDict(populate_by_name=True)


class CroppedImagesResponse(BaseModel):
    """Cropped image variant details."""

    id: int = Field(alias="Id")
    image_id: int = Field(alias="ImageId")
    program_id: int = Field(alias="ProgramId")
    ratio: str = Field(alias="Ratio")
    image_url: str = Field(alias="ImageUrl")
    language_id: int = Field(alias="LanguageId")
    image_type_id: int = Field(alias="ImageTypeId")
    status: int = Field(alias="Status")
    crop_image_width: Optional[int] = Field(default=None, alias="CropImageWidth")
    crop_image_height: Optional[int] = Field(default=None, alias="CropImageHeight")
    crop_image_position: Optional[str] = Field(default=None, alias="CropImagePosition")
    crop_image_cropped_position: Optional[str] = Field(
        default=None, alias="CropImageCroppedPosition"
    )
    base64_value: Optional[str] = Field(default=None, alias="Base64Value")

    model_config = ConfigDict(populate_by_name=True)


class CropedImageInfoResponse(BaseModel):
    """Cropped image info response with variants list."""

    id: int = Field(alias="Id")
    program_id: int = Field(alias="ProgramId")
    provider_id: int = Field(alias="ProviderId")
    provider: str = Field(alias="Provider")
    programme_title: str = Field(alias="ProgrammeTitle")
    programme_type: str = Field(alias="ProgrammeType")
    image_url: str = Field(alias="ImageUrl")
    status: int = Field(alias="Status")
    reason_id: int = Field(alias="ReasonId")
    language_id: int = Field(alias="LanguageId")
    language: str = Field(alias="Language")
    image_type: str = Field(alias="ImageType")
    reject_reason: str = Field(alias="RejectReason")
    image_type_id: int = Field(alias="ImageTypeId")
    rights_id: int = Field(alias="RightsId")
    rights_name: Optional[str] = Field(default=None, alias="RightsName")
    previous_state: int = Field(alias="PreviousState")
    current_state: int = Field(alias="CurrentState")
    base64_image: Optional[str] = Field(default=None, alias="Base64Image")
    operator_current_state: str = Field(alias="OperatorCurrentState")
    cropped_images: List[CroppedImagesResponse] = Field(alias="CroppedImages")

    model_config = ConfigDict(populate_by_name=True)


class CroppedImageRequest(BaseModel):
    """Request payload describing a single cropped rendition to persist."""

    id: int = Field(alias="Id") # id from aspectratio table
    image_id: int = Field(alias="ImageId") # id from programimage table
    program_id: int = Field(alias="ProgramId")
    ratio: str = Field(alias="Ratio")
    base64: Optional[str] = Field(default=None, alias="Base64")
    image_url: Optional[str] = Field(default=None, alias="ImageUrl")
    status: int = Field(alias="Status")
    language_id: Optional[int] = Field(default=None, alias="language_id")
    image_type_id: Optional[int] = Field(default=None, alias="image_type_id")
    public_url: Optional[str] = Field(default=None, alias="publicurl")
    crop_image_width: Optional[int] = Field(default=None, alias="CropImageWidth")
    crop_image_height: Optional[int] = Field(default=None, alias="CropImageHeight")
    crop_image_position: Optional[str] = Field(default=None, alias="CropImagePosition")
    crop_image_cropped_position: Optional[str] = Field(
        default=None, alias="CropImageCroppedPosition"
    )

    model_config = ConfigDict(populate_by_name=True)


class SavedCropedImagesInfoRequest(BaseModel):
    """Request item to save cropped images for a program/image."""

    id: int = Field(alias="Id")  # id from programimage table
    program_id: int = Field(alias="ProgramId")
    image_type_id: int = Field(alias="ImageTypeId")
    image_language_id: int = Field(alias="ImageLanuageId")
    status: int = Field(alias="Status")
    current_state: int = Field(alias="CurrentState")
    previous_state: int = Field(alias="PreviousState")
    reason_id: int = Field(alias="ReasonId")
    user_id: int = Field(alias="UserId")
    cropped_images: List[CroppedImageRequest] = Field(
        default_factory=list, alias="CroppedImages"
    )

    model_config = ConfigDict(populate_by_name=True)


class UpdateCroppedImageInfoRequest(BaseModel):
    """Request item to update cropped images metadata/positions."""

    id: int = Field(alias="Id")
    program_id: int = Field(alias="ProgramId")
    image_id: int = Field(alias="ImageId")
    image_type_id: int = Field(alias="ImageTypeId")
    image_language_id: int = Field(alias="ImageLanuageId")
    status: int = Field(alias="Status")
    current_state: int = Field(alias="CurrentState")
    reason_id: int = Field(alias="ReasonId")
    user_id: int = Field(alias="UserId")
    cropped_images: List[CroppedImageRequest] = Field(
        default_factory=list, alias="CroppedImages"
    )

    model_config = ConfigDict(populate_by_name=True)


# class Providers(BaseModel):
#     """Provider dashboard row."""

#     provider: str = Field(alias="provider")
#     crawled: int = Field(alias="crawled")
#     remainings: int = Field(alias="remainings")
#     inprogress: int = Field(alias="inprogress")
#     completed: int = Field(alias="completed")
#     qainprogress: int = Field(alias="qainprogress")
#     qacompleted: int = Field(alias="qacompleted")
#     operatorrejected: int = Field(alias="operatorrejected")
#     qarejected: int = Field(alias="qarejected")

#     model_config = ConfigDict(populate_by_name=True)

class Providers(BaseModel):
    """Provider dashboard row."""

    provider: str = Field(alias="provider")
    crawled: int = Field(alias="crawled")
    remainings: int = Field(alias="remainings")
    operator_inprogress: int = Field(alias="inprogress")
    operator_completed: int = Field(alias="completed")
    operator_rejected: int = Field(alias="operatorrejected")
    qa_inprogress: int = Field(alias="qainprogress")
    qa_completed: int = Field(alias="qacompleted")
    qa_rejected: int = Field(alias="qarejected")

    model_config = ConfigDict(populate_by_name=True)

class Total(BaseModel):
    """Aggregated dashboard totals."""

    crawled: int = Field(alias="Crawled")
    remainings: int = Field(alias="Remainings")
    operator_inprogress: int = Field(alias="OperatorInprogress")
    operator_completed: int = Field(alias="OperatorCompleted")
    operator_rejected: int = Field(alias="OperatorRejected")
    qa_inprogress: int = Field(alias="QAInprogress")
    qa_completed: int = Field(alias="QACompleted")
    qa_rejected: int = Field(alias="QARejected")

    model_config = ConfigDict(populate_by_name=True)


class CroppedImageReport(BaseModel):
    """Flattened reporting row."""

    id: int = Field(alias="id")
    programid: int = Field(alias="programid")
    usertypeid: int = Field(alias="usertypeid")
    statusid: int = Field(alias="statusid")
    currentstateid: int = Field(alias="currentstateid")
    rightid: int = Field(alias="rightid")
    programtype: str = Field(alias="programtype")
    imagetype: str = Field(alias="imagetype")
    imagelanguage: str = Field(alias="imagelanguage")
    imageurl: str = Field(alias="imageurl")
    firstname: str = Field(alias="firstname")
    lastname: str = Field(alias="lastname")
    usertype: str = Field(alias="usertype")
    status: str = Field(alias="status")
    rejectreason: str = Field(alias="rejectreason")
    rightname: str = Field(alias="rightname")
    aspectratio: str = Field(alias="aspectratio")
    dateupdated: str = Field(alias="dateupdated")
    dateupdated_datetime: Optional[str] = Field(default=None, alias="dateupdated_datetime")

    model_config = ConfigDict(populate_by_name=True)


class Role(BaseModel):
    """Role entity."""

    role: str = Field(alias="role")

    model_config = ConfigDict(populate_by_name=True)


class RoleUpdateRequest(BaseModel):
    """Role rename request."""

    existingRole: str = Field(alias="existingRole")
    updatedRole: str = Field(alias="updatedRole")

    model_config = ConfigDict(populate_by_name=True)


class Rule(BaseModel):
    """Rule entity used for workflow throttling."""

    id: Optional[int] = Field(default=None, alias="id")
    percentage: int = Field(alias="percentage")
    status: str = Field(alias="status")
    isactive: Optional[int] = Field(default=1, alias="isactive")

    model_config = ConfigDict(populate_by_name=True)


class User(BaseModel):
    """User entity used for registration and updates."""

    user_id: Optional[int] = Field(default=None, alias="UserId")
    first_name: Optional[str] = Field(default=None, alias="FirstName")
    last_name: Optional[str] = Field(default=None, alias="LastName")
    user_name: Optional[str] = Field(default=None, alias="UserName")
    password: Optional[str] = Field(default=None, alias="Password")
    token: Optional[str] = Field(default=None, alias="Token")
    user_role: Optional[str] = Field(default=None, alias="UserRole")
    stored_salt: Optional[str] = Field(default=None, alias="StoredSalt")
    email: Optional[str] = Field(default=None, alias="Email")
    is_active: Optional[int] = Field(default=None, alias="IsActive")

    model_config = ConfigDict(populate_by_name=True)


class Login(BaseModel):
    """Login request model."""

    email_id: str = Field(alias="EmailId")
    role_id: Optional[int] = Field(default=None, alias="RoleId")

    model_config = ConfigDict(populate_by_name=True)


class QCdisable(BaseModel):
    """QA role toggle status."""

    status: str = Field(alias="status")
    message: Optional[str] = Field(default=None, alias="message")

    model_config = ConfigDict(populate_by_name=True)


class PagedResponse(BaseModel):
    """Paged list wrapper mirroring .NET PagedResponse.

    Args:
        items: Page items
        current_page: Current page number
        page_size: Items per page
        total_pages: Total pages
        total_count: Total items count
    """

    items: List[object] = Field(alias="items")
    current_page: int = Field(alias="current_page")
    page_size: int = Field(alias="page_size")
    total_pages: int = Field(alias="total_pages")
    total_count: int = Field(alias="total_count")

    model_config = ConfigDict(populate_by_name=True)
