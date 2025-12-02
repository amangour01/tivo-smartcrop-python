"""Pydantic models mirroring .NET SmartCrop entity contracts.

This module defines request and response schemas that align with the legacy
.NET backend. Each model preserves the original property names via field
aliases so existing clients can keep using PascalCase payloads while Python
code interacts with idiomatic snake_case attributes.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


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

    id: int = Field(
        alias="Id",
        validation_alias=AliasChoices("Id", "id"),
    )  # id from aspectratio table
    image_id: int = Field(
        alias="ImageId",
        validation_alias=AliasChoices("ImageId", "imageId", "image_id"),
    )  # id from programimage table
    program_id: int = Field(
        alias="ProgramId",
        validation_alias=AliasChoices("ProgramId", "programId", "program_id"),
    )
    ratio: str = Field(alias="Ratio", validation_alias=AliasChoices("Ratio", "ratio"))
    base64: Optional[str] = Field(
        default=None,
        alias="Base64",
        validation_alias=AliasChoices("Base64", "base64"),
    )
    image_url: Optional[str] = Field(
        default=None,
        alias="ImageUrl",
        validation_alias=AliasChoices("ImageUrl", "imageUrl", "image_url"),
    )
    status: int = Field(alias="Status", validation_alias=AliasChoices("Status", "status"))
    language_id: Optional[int] = Field(
        default=None,
        alias="language_id",
        validation_alias=AliasChoices("language_id", "LanguageId", "languageId"),
    )
    image_type_id: Optional[int] = Field(
        default=None,
        alias="image_type_id",
        validation_alias=AliasChoices(
            "image_type_id", "ImageTypeId", "imageTypeId"
        ),
    )
    public_url: Optional[str] = Field(
        default=None,
        alias="publicurl",
        validation_alias=AliasChoices("publicurl", "PublicUrl", "publicUrl"),
    )
    crop_image_width: Optional[int] = Field(
        default=None,
        alias="CropImageWidth",
        validation_alias=AliasChoices("CropImageWidth", "cropImageWidth"),
    )
    crop_image_height: Optional[int] = Field(
        default=None,
        alias="CropImageHeight",
        validation_alias=AliasChoices("CropImageHeight", "cropImageHeight"),
    )
    crop_image_position: Optional[str] = Field(
        default=None,
        alias="CropImagePosition",
        validation_alias=AliasChoices("CropImagePosition", "cropImagePosition"),
    )
    crop_image_cropped_position: Optional[str] = Field(
        default=None,
        alias="CropImageCroppedPosition",
        validation_alias=AliasChoices(
            "CropImageCroppedPosition", "cropImageCroppedPosition"
        ),
    )

    model_config = ConfigDict(populate_by_name=True)


class SavedCropedImagesInfoRequest(BaseModel):
    """Request item to save cropped images for a program/image."""

    id: int = Field(
        alias="Id",
        validation_alias=AliasChoices("Id", "id"),
    )  # id from programimage table
    program_id: int = Field(
        alias="ProgramId",
        validation_alias=AliasChoices("ProgramId", "programId", "program_id"),
    )
    image_type_id: int = Field(
        alias="ImageTypeId",
        validation_alias=AliasChoices("ImageTypeId", "imageTypeId", "image_type_id"),
    )
    image_language_id: int = Field(
        alias="ImageLanuageId",
        validation_alias=AliasChoices(
            "ImageLanuageId",
            "ImageLanguageId",
            "imageLanguageId",
            "imageLanuageId",
            "image_language_id",
        ),
    )
    status: int = Field(alias="Status", validation_alias=AliasChoices("Status", "status"))
    current_state: int = Field(
        default=0,
        alias="CurrentState",
        validation_alias=AliasChoices("CurrentState", "currentState", "current_state"),
    )
    previous_state: int = Field(
        default=0,
        alias="PreviousState",
        validation_alias=AliasChoices(
            "PreviousState", "previousState", "previous_state"
        ),
    )
    reason_id: int = Field(
        default=0,
        alias="ReasonId",
        validation_alias=AliasChoices("ReasonId", "reasonId", "reason_id"),
    )
    user_id: int = Field(
        alias="UserId",
        validation_alias=AliasChoices("UserId", "userId", "user_id"),
    )
    cropped_images: List[CroppedImageRequest] = Field(
        default_factory=list,
        alias="CroppedImages",
        validation_alias=AliasChoices("CroppedImages", "croppedImages"),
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
