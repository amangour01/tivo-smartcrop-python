"""Business services for SmartCrop APIs and batch workflows."""

from __future__ import annotations

from typing import Dict, Iterable, List, Optional

import math
import base64
from datetime import datetime, timezone

import httpx
import pandas as pd
from botocore.exceptions import ClientError

from src.core.log import logger
from src.settings.config import app_settings
from src.db.postgresql.postgresql import postgresql_obj__xperi_db as pg
from src.cloud_services.aws.aws_wrapper import aws__boto_wrapper

from src.app.smartcrop.common.constants import CurrentState, Status
from src.app.smartcrop.common.models import (
    CropedImageInfoResponse,
    CroppedImageReport,
    CroppedImageRequest,
    CroppedImagesResponse,
    ImageInfoResponse,
    Login,
    Providers,
    QCdisable,
    Role,
    Rule as RuleModel,
    SavedCropedImagesInfoRequest,
    Total,
    UpdateCroppedImageInfoRequest,
    User,
)


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class BaseService:
    """Common helpers for SmartCrop service implementations."""

    def __init__(self) -> None:
        self._db = pg

    async def _select(self, query: str, params: Optional[dict] = None) -> Optional[pd.DataFrame]:
        return await self._db.execute_query_async(query, params or {})

    async def _execute(self, query: str, params: Optional[dict] = None) -> None:
        await self._db.execute_query_async(query, params or {})

    @staticmethod
    def _records(frame: Optional[pd.DataFrame]) -> List[dict]:
        if frame is None or frame.empty:
            return []
        return frame.to_dict(orient="records")


class ImageService(BaseService):
    """Image workflow operations mirroring the legacy .NET implementation."""

    def __init__(self) -> None:
        super().__init__()
        settings = app_settings.get("smartcrop_service", {})
        cdn_settings = settings.get("cdn", {})
        self._upload_log = settings.get("logging", {}).get("upload_log_file")

        bucket_path = "xperi-uat/web_extraction"
        bucket_name, _, prefix = bucket_path.partition("/")
        self._s3_bucket = "xperi-uat"
        self._s3_directory = f"/{prefix}/smartcrop"

        origin_fallback = f"https://{self._s3_bucket}.s3.amazonaws.com"
        if self._s3_directory:
            origin_fallback = f"{origin_fallback}/{self._s3_directory.strip('/')}"
        self._s3_origin = (cdn_settings.get("origin_base_url") or origin_fallback).rstrip("/")
        self._s3_rewrite = (cdn_settings.get("rewrite_base_url") or self._s3_origin).rstrip("/")

        if not self._s3_origin:
            raise ValueError("Unable to determine SmartCrop S3 origin URL")

    # ------------------------------------------------------------------ #
    # internal helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _normalize_base64(payload: str) -> bytes:
        clean = payload.split(",", 1)[-1]
        return base64.b64decode(clean, validate=True)

    def _s3_key(self, program_id: int, filename: str) -> str:
        prefix = self._s3_directory.strip("/")
        if prefix:
            return f"{prefix}/{program_id}/{filename}"
        return f"{program_id}/{filename}"

    def _origin_url(self, program_id: int, filename: str) -> str:
        return f"{self._s3_origin.rstrip('/')}/{self._s3_key(program_id, filename)}"

    def _rewrite_url(self, url: str) -> str:
        if url and url.startswith(self._s3_origin):
            return url.replace(self._s3_origin, self._s3_rewrite, 1)
        return url

    @staticmethod
    def _image_filename(image_id: int, ratio: str) -> str:
        return f"{image_id}_Image_{ratio.replace(':', '_')}.jpg"

    async def _upload_base64_image(self, program_id: int, filename: str, payload: str) -> str:
        data = self._normalize_base64(payload)
        key = self._s3_key(program_id, filename)
        # add unique current timestamp to avoid caching issues
        timestamp = int(datetime.now(timezone.utc).timestamp())
        key = f"{key}?t={timestamp}"

        s3_client = aws__boto_wrapper.s3_client
        put_kwargs = {
            "Bucket": self._s3_bucket,
            "Key": key,
            "Body": data,
            "ContentType": "image/jpeg",
        }
        try:
            s3_client.put_object(**put_kwargs)
        except ClientError as exc:
            error = exc.response.get("Error", {}) if hasattr(exc, "response") else {}
            code = (error.get("Code") or "").upper()
            message = error.get("Message") or ""
            if code in {"ACCESSDENIED", "INVALIDREQUEST"} and "ACL" in message:
                logger.log_agnostic(
                    level="WARNING",
                    message=(
                        "S3 bucket rejects ACLs; retrying upload without ACL | "
                        f"bucket={self._s3_bucket}, key={key}, error_message={message}"
                    ),
                )
                s3_client.put_object(**put_kwargs)
            else:
                logger.log_agnostic(
                    level="ERROR",
                    message=(
                        "S3 upload failed | "
                        f"bucket={self._s3_bucket}, key={key}, error={exc}"
                    ),
                )
                raise
        # url = self._origin_url(program_id, filename)
        url = f"s3://{self._s3_bucket}/{key}"
        logger.log_agnostic(
            level="INFO",
            message=f"Uploaded cropped image key={key}",
        )
        return url

    async def _download_base64(self, url: str) -> Optional[str]:
        if not url:
            return None
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(url)
                response.raise_for_status()
                return base64.b64encode(response.content).decode("ascii")
        except httpx.HTTPError as exc:
            logger.log_agnostic(
                level="WARNING",
                message=(
                    "Unable to download image for base64 conversion | "
                    f"url={url}, error={exc}"
                ),
            )
            return None

    def _program_image_to_response(self, row: dict) -> ImageInfoResponse:
        response = ImageInfoResponse(
            id=int(row.get("id", 0)),
            provider=str(row.get("provider", "")),
            provider_id=int(row.get("provider_id", 0)),
            program_id=int(row.get("link_object_id", 0)),
            programme_title=str(row.get("link_object_name", "")),
            programme_type=str(row.get("link_object_type") or ""),
            image_url=str(row.get("image_file_path") or ""),
            image_type_id=int(row.get("image_type_id", 0)),
            image_language=int(row.get("language_id", 0)),
            status=int(row.get("status", 0)),
            rights_id=int(row.get("rights_id", 0)),
            rights_name=row.get("rights_name"),
            current_state=int(row.get("currentstate", 0)),
            previous_state=int(row.get("previous_state") or 0),
            base64_image=None,
            source_id=int(row.get("source_id", 0)),
            source_name=row.get("source_name"),
        )

        if response.image_url:
            response.image_url = self._rewrite_url(response.image_url)

        return response


    def _aspect_ratio_to_response(self, row: dict) -> CroppedImagesResponse:
        return CroppedImagesResponse(
            id=int(row["aspectratioid"]),
            image_id=int(row["imageid"]),
            program_id=int(row["programid"]),
            ratio=row.get("ratio", ""),
            image_url=self._rewrite_url(row.get("aspectsimageurl", "")),
            language_id=int(row.get("language_id") or 0),
            image_type_id=int(row.get("image_type_id") or 0),
            status=int(row.get("status") or Status.OPERATOR.value),
            crop_image_width=row.get("crop_image_width"),
            crop_image_height=row.get("crop_image_height"),
            crop_image_position=row.get("crop_image_position"),
            crop_image_cropped_position=row.get("crop_image_cropped_position"),
            base64_value=None,
        )

    # ------------------------------------------------------------------ #
    # public API
    # ------------------------------------------------------------------ #
    async def get_image_info(self, provider_name: str, user: int) -> List[ImageInfoResponse]:
        query = """
            SELECT *
            FROM smartcrop_programimage
            WHERE provider = :provider
              AND status = :status
              AND currentstate = :state
            ORDER BY link_object_id, id
        """
        df = await self._select(
            query,
            {
                "provider": provider_name,
                "status": Status.OPERATOR.value,
                "state": CurrentState.NEW.value,
            },
        )
        records = self._records(df)
        if not records:
            return []

        first_program = records[0]["link_object_id"]
        target = [row for row in records if row["link_object_id"] == first_program]

        updated_ids: List[int] = []
        for row in target:
            image_id = int(row["id"])
            updated_ids.append(image_id)
            previous_state = int(row.get("currentstate") or 0)
            created_by = row.get("modifiedby") or row.get("createdby") or 0
            await self._execute(
                """
                UPDATE smartcrop_programimage
                SET currentstate = :current,
                    previous_state = :previous,
                    datemodified = NOW(),
                    createdby = :created_by,
                    modifiedby = :modified_by
                WHERE id = :id
                """,
                {
                    "current": CurrentState.IN_PROGRESS.value,
                    "previous": previous_state,
                    "created_by": int(created_by),
                    "modified_by": int(user),
                    "id": image_id,
                },
            )

        if not updated_ids:
            return []

        placeholders = ", ".join(f":id_{idx}" for idx, _ in enumerate(updated_ids))
        refreshed_df = await self._select(
            f"""
            SELECT *
            FROM smartcrop_programimage
            WHERE id IN ({placeholders})
            ORDER BY link_object_id, id
            """,
            {f"id_{idx}": image_id for idx, image_id in enumerate(updated_ids)},
        )
        refreshed_records = self._records(refreshed_df)
        if not refreshed_records:
            return []

        refreshed_lookup = {int(row["id"]): row for row in refreshed_records}

        responses: List[ImageInfoResponse] = []
        for image_id in updated_ids:
            refreshed_row = refreshed_lookup.get(image_id)
            if not refreshed_row:
                continue
            resp = self._program_image_to_response(refreshed_row)
            if resp.image_url:
                resp.base64_image = await self._download_base64(resp.image_url)
            responses.append(resp)

        return responses

    async def save_cropped_images_info(
        self,
        items: Iterable[SavedCropedImagesInfoRequest],
        content_root: str,
        domain: str,
    ) -> bool:
        """Save cropped images metadata and content.
        Args:
            items: Items to save
            content_root: Root path for content storage (not used in S3)
            domain: Domain for constructing public URLs
            process -
                1. update the status and current state based on cropped images presence
                2. upload cropped images to S3
                3. insert/update cropped image records in aspectratioimages table
        Returns:
            bool: Success/failure
        """

        for request in items:
            exists = self._records(
                await self._select(
                    "SELECT id FROM smartcrop_programimage WHERE id = :id",
                    {"id": request.id},
                )
            )
            if not exists:
                logger.log_agnostic(
                        level="WARNING",
                        message=(
                            "Program image not found for cropped save | "
                            f"program_image_id={request.id}"
                        ),
                    )
                return False

            has_crops = bool(request.cropped_images)
            new_status = Status.QA.value if has_crops else Status.OPERATOR.value
            new_state = CurrentState.NEW.value if has_crops else CurrentState.REJECTED.value

            await self._execute(
                """
                UPDATE smartcrop_programimage
                SET image_type_id = :image_type_id,
                    language_id = :language_id,
                    reason_id = :reason_id,
                    status = :status,
                    currentstate = :state,
                    datemodified = NOW(),
                    modifiedby = :user_id
                WHERE id = :id
                """,
                {
                    "image_type_id": request.image_type_id,
                    "language_id": request.image_language_id,
                    "reason_id": request.reason_id,
                    "status": new_status,
                    "state": new_state,
                    "user_id": request.user_id,
                    "id": request.id,
                },
            )

            if not has_crops:
                continue

            for crop in request.cropped_images:
                filename = self._image_filename(crop.image_id, crop.ratio)
                image_url = await self._upload_base64_image(request.program_id, filename, crop.base64 or "")

                lookup = self._records(
                    await self._select(
                        """
                        SELECT aspectratioid
                        FROM smartcrop_aspectratioimages
                        WHERE programid = :program_id
                          AND imageid = :image_id
                          AND ratio = :ratio
                        LIMIT 1
                        """,
                        {
                            "program_id": request.program_id,
                            "image_id": crop.image_id,
                            "ratio": crop.ratio,
                        },
                    )
                )

                params = {
                    "program_id": request.program_id,
                    "image_id": crop.image_id,
                    "ratio": crop.ratio,
                    "image_url": image_url,
                    "status": crop.status,
                    "language_id": crop.language_id or request.image_language_id,
                    "image_type_id": crop.image_type_id or request.image_type_id,
                    "public_url": image_url,
                    "user_id": request.user_id,
                    "crop_width": crop.crop_image_width,
                    "crop_height": crop.crop_image_height,
                    "crop_position": crop.crop_image_position,
                    "crop_crop_position": crop.crop_image_cropped_position,
                }

                if lookup:
                    await self._execute(
                        """
                        UPDATE smartcrop_aspectratioimages
                        SET aspectsimageurl = :image_url,
                            status = :status,
                            language_id = :language_id,
                            image_type_id = :image_type_id,
                            publicurl = :public_url,
                            datemodified = NOW(),
                            modifiedby = :user_id,
                            crop_image_width = :crop_width,
                            crop_image_height = :crop_height,
                            crop_image_position = :crop_position,
                            crop_image_cropped_position = :crop_crop_position
                        WHERE id = :aspect_id
                        """,
                        {**params, "aspect_id": lookup[0]["id"]},
                    )
                else:
                    await self._execute(
                        """
                        INSERT INTO smartcrop_aspectratioimages (
                            programid,
                            imageid,
                            ratio,
                            aspectsimageurl,
                            status,
                            language_id,
                            image_type_id,
                            publicurl,
                            datecreated,
                            datemodified,
                            createdby,
                            modifiedby,
                            crop_image_width,
                            crop_image_height,
                            crop_image_position,
                            crop_image_cropped_position
                        )
                        VALUES (
                            :program_id,
                            :image_id,
                            :ratio,
                            :image_url,
                            :status,
                            :language_id,
                            :image_type_id,
                            :public_url,
                            NOW(),
                            NOW(),
                            :user_id,
                            :user_id,
                            :crop_width,
                            :crop_height,
                            :crop_position,
                            :crop_crop_position
                        )
                        """,
                        params,
                    )

        return True


    async def get_cropped_image_info(self, program_id: int, user: int) -> List[CropedImageInfoResponse]:
        """Return programme images with their cropped variants for QA workflow.

        Mirrors the legacy .NET logic by locking the programme for the current user,
        loading associated aspect-ratio images, enriching with lookup metadata,
        and hydrating base64 payloads for every image variant.

        Args:
            program_id: Programme identifier whose images should be loaded.
            user: User identifier requesting the lock.

        Returns:
            Ordered list of programme images along with their cropped aspect variants.
        """

        program_df = await self._select(
            """
            SELECT *
            FROM smartcrop_programimage
            WHERE link_object_id = :program_id
              AND (
                    (status = :qa AND currentstate = :state_new)
                 OR (status = :operator AND currentstate = :state_rejected)
              )
            ORDER BY id
            """,
            {
                "program_id": program_id,
                "qa": Status.QA.value,
                "operator": Status.OPERATOR.value,
                "state_new": CurrentState.NEW.value,
                "state_rejected": CurrentState.REJECTED.value,
            },
        )
        program_rows = self._records(program_df)
        if not program_rows:
            return []

        original_state: Dict[int, int] = {
            int(row["id"]): int(row.get("currentstate") or 0) for row in program_rows
        }
        status_by_id: Dict[int, int] = {
            int(row["id"]): int(row.get("status") or 0) for row in program_rows
        }

        locked_rows: List[dict] = []
        for row in program_rows:
            previous_state = (
                CurrentState.REJECTED.value
                if int(row.get("currentstate") or 0) == CurrentState.REJECTED.value
                else CurrentState.NEW.value
            )
            await self._execute(
                """
                UPDATE smartcrop_programimage
                SET previous_state = :previous_state,
                    currentstate = :current_state,
                    datemodified = NOW(),
                    createdby = modifiedby,
                    modifiedby = :user_id
                WHERE id = :id
                """,
                {
                    "previous_state": previous_state,
                    "current_state": CurrentState.IN_PROGRESS.value,
                    "user_id": user,
                    "id": row["id"],
                },
            )

            row_copy = dict(row)
            row_copy["previous_state"] = previous_state
            row_copy["currentstate"] = CurrentState.IN_PROGRESS.value
            row_copy["modifiedby"] = user
            row_copy["createdby"] = row.get("modifiedby")
            locked_rows.append(row_copy)

        aspect_df = await self._select(
            """
            SELECT *
            FROM smartcrop_aspectratioimages
            WHERE programid = :program_id
              AND status IN (:operator, :qa)
            ORDER BY aspectratioid
            """,
            {
                "program_id": program_id,
                "operator": Status.OPERATOR.value,
                "qa": Status.QA.value,
            },
        )
        aspect_records = self._records(aspect_df)

        languages = {
            row["id"]: row["title"]
            for row in self._records(await self._select("SELECT id, title FROM smartcrop_imagelanguage_lookup"))
        }
        image_types = {
            row["id"]: row["title"]
            for row in self._records(await self._select("SELECT id, title FROM smartcrop_imagetype_lookup"))
        }
        reject_reasons = {
            row["id"]: row["reason"]
            for row in self._records(await self._select("SELECT id, reason FROM smartcrop_rejectreason_lookup"))
        }

        aspect_by_image: Dict[int, List[CroppedImagesResponse]] = {}
        for record in aspect_records:
            response = self._aspect_ratio_to_response(record)
            if response.image_url:
                response.base64_value = await self._download_base64(response.image_url)
            aspect_by_image.setdefault(response.image_id, []).append(response)

        responses: List[CropedImageInfoResponse] = []
        for row in locked_rows:
            image_url = self._rewrite_url(row.get("image_file_path", ""))
            image_id = int(row["id"])
            language_id = int(row.get("language_id") or 0)
            image_type_id = int(row.get("image_type_id") or 0)
            reason_id = int(row.get("reason_id") or 0)

            operator_state = ""
            if status_by_id.get(image_id) == Status.OPERATOR.value and original_state.get(image_id) == CurrentState.REJECTED.value:
                operator_state = "Rejected"
            if status_by_id.get(image_id) == Status.QA.value and original_state.get(image_id) == CurrentState.NEW.value:
                operator_state = "Completed"

            response = CropedImageInfoResponse(
                id=image_id,
                program_id=int(row.get("link_object_id") or 0),
                provider_id=int(row.get("provider_id") or 0),
                provider=row.get("provider", ""),
                programme_title=row.get("link_object_name", ""),
                programme_type=row.get("link_object_type", ""),
                image_url=image_url,
                status=status_by_id.get(image_id, 0),
                reason_id=reason_id,
                language_id=language_id,
                language=languages.get(language_id, ""),
                image_type=image_types.get(image_type_id, ""),
                reject_reason=reject_reasons.get(reason_id, ""),
                image_type_id=image_type_id,
                rights_id=int(row.get("rights_id") or 0),
                rights_name=row.get("rights_name"),
                previous_state=int(row.get("previous_state") or -1),
                current_state=int(row.get("currentstate") or 0),
                base64_image=await self._download_base64(image_url) if image_url else None,
                operator_current_state=operator_state,
                cropped_images=aspect_by_image.get(image_id, []),
            )
            responses.append(response)

        return responses

    async def delete_cropped_image_info(self, program_id: int, id: int, imageid: int) -> bool:
        await self._execute(
            """
            DELETE FROM smartcrop_aspectratioimages
            WHERE programid = :program_id AND aspectratioid = :aspect_id AND imageid = :image_id
            """,
            {"program_id": program_id, "aspect_id": id, "image_id": imageid},
        )
        return True

    async def update_status(self, program_id: int, status: int, current_state: int) -> bool:
        await self._execute(
            """
            UPDATE smartcrop_programimage
            SET status = :status,
                currentstate = :state,
                datemodified = NOW()
            WHERE link_object_id = :program_id
              AND currentstate = :expected
            """,
            {
                "status": status,
                "state": current_state,
                "program_id": program_id,
                "expected": CurrentState.IN_PROGRESS.value,
            },
        )
        return True

    async def update_user_lock_status(self, user_id: int) -> bool:
        locked = self._records(
            await self._select(
                """
                SELECT id, previous_state
                FROM smartcrop_programimage
                WHERE modifiedby = :user_id
                  AND currentstate = :state
                """,
                {"user_id": user_id, "state": CurrentState.IN_PROGRESS.value},
            )
        )
        for row in locked:
            next_state = (
                int(row.get("previous_state") or -1)
                if int(row.get("previous_state") or -1) == CurrentState.REJECTED.value
                else CurrentState.NEW.value
            )
            await self._execute(
                """
                UPDATE smartcrop_programimage
                SET currentstate = :state,
                    previous_state = -1,
                    modifiedby = createdby,
                    datemodified = NOW()
                WHERE id = :id
                """,
                {"state": next_state, "id": row["id"]},
            )
        return True

    async def update_cropped_image_info(
        self,
        items: Iterable[UpdateCroppedImageInfoRequest],
    ) -> bool:

        """Updates cropped image information and aspect ratio images in the database.

        This method processes a batch of cropped image update requests, updating both the
        parent program image metadata and the associated aspect ratio images. For each crop,
        it handles image uploads if needed and either updates existing aspect ratio records
        or inserts new ones.

        Args:
            items: An iterable of UpdateCroppedImageInfoRequest objects containing the
                image metadata and cropped image details to be updated.

        Returns:
            bool: True if all updates are completed successfully.

        Raises:
            Any exceptions raised by self._execute() or self._select() methods during
            database operations or file uploads.
        """
        for item in items:
            await self._execute(
                """
                UPDATE smartcrop_programimage
                SET image_type_id = :image_type_id,
                    language_id = :language_id,
                    status = :status,
                    currentstate = :state,
                    reason_id = :reason_id,
                    datemodified = NOW(),
                    modifiedby = :user_id
                WHERE id = :id
                """,
                {
                    "image_type_id": item.image_type_id,
                    "language_id": item.image_language_id,
                    "status": item.status,
                    "state": item.current_state,
                    "reason_id": item.reason_id,
                    "user_id": item.user_id,
                    "id": item.id,
                },
            )

            for crop in item.cropped_images:
                existing = self._records(
                    await self._select(
                        """
                        SELECT *
                        FROM smartcrop_aspectratioimages
                        WHERE programid = :program_id
                          AND imageid = :image_id
                          AND (aspectratioid = :aspect_id OR ratio = :ratio)
                        ORDER BY aspectratioid DESC
                        LIMIT 1
                        """,
                        {
                            "program_id": item.program_id,
                            "image_id": item.image_id,
                            "aspect_id": crop.id,
                            "ratio": crop.ratio,
                        },
                    )
                )

                filename = self._image_filename(item.image_id, crop.ratio)
                payload = crop.base64 or (await self._download_base64(crop.public_url)) if crop.public_url else None
                image_url = None
                if payload:
                    image_url = await self._upload_base64_image(item.program_id, filename, payload)

                params = {
                    "ratio": crop.ratio,
                    "status": crop.status,
                    "language_id": crop.language_id or item.image_language_id,
                    "image_type_id": crop.image_type_id or item.image_type_id,
                    "image_url": image_url,
                    "crop_width": crop.crop_image_width,
                    "crop_height": crop.crop_image_height,
                    "crop_position": crop.crop_image_position,
                    "crop_crop_position": crop.crop_image_cropped_position,
                    "user_id": item.user_id,
                }

                if existing:
                    params.update({"aspect_id": existing[0]["aspectratioid"]})
                    await self._execute(
                        """
                        UPDATE smartcrop_aspectratioimages
                        SET ratio = :ratio,
                            status = :status,
                            language_id = :language_id,
                            image_type_id = :image_type_id,
                            aspectsimageurl = COALESCE(:image_url, aspectsimageurl),
                            publicurl = COALESCE(:image_url, publicurl),
                            crop_image_width = :crop_width,
                            crop_image_height = :crop_height,
                            crop_image_position = :crop_position,
                            crop_image_cropped_position = :crop_crop_position,
                            datemodified = NOW(),
                            modifiedby = :user_id
                        WHERE aspectratioid = :aspect_id
                        """,
                        params,
                    )
                else:
                    if not image_url:
                        continue
                    params.update(
                        {
                            "program_id": item.program_id,
                            "image_id": item.image_id,
                            "user_id": item.user_id,
                        }
                    )
                    await self._execute(
                        """
                        INSERT INTO smartcrop_aspectratioimages (
                            programid,
                            imageid,
                            ratio,
                            aspectsimageurl,
                            status,
                            language_id,
                            image_type_id,
                            publicurl,
                            datecreated,
                            datemodified,
                            createdby,
                            modifiedby,
                            crop_image_width,
                            crop_image_height,
                            crop_image_position,
                            crop_image_cropped_position
                        )
                        VALUES (
                            :program_id,
                            :image_id,
                            :ratio,
                            :image_url,
                            :status,
                            :language_id,
                            :image_type_id,
                            :image_url,
                            NOW(),
                            NOW(),
                            :user_id,
                            :user_id,
                            :crop_width,
                            :crop_height,
                            :crop_position,
                            :crop_crop_position
                        )
                        """,
                        params,
                    )

        return True


class DashboardService(BaseService):
    """Dashboard totals and provider list operations."""

    async def get_totals(self) -> Total:
        df = await self._select("SELECT * FROM view_smartcrop_total LIMIT 1")
        record = self._records(df)[0] if df is not None and not df.empty else {}

        logger.log_agnostic(level="INFO", message="Dashboard totals retrieved")
        return Total(
            crawled=int(record.get("crawled") or 0),
            remainings=int(record.get("remainings") or 0),
            operator_inprogress=int(record.get("operatorinprogress") or 0),
            operator_completed=int(record.get("operatorcompleted") or 0),
            operator_rejected=int(record.get("operatorrejected") or 0),
            qa_inprogress=int(record.get("qainprogress") or 0),
            qa_completed=int(record.get("qacompleted") or 0),
            qa_rejected=int(record.get("qarejected") or 0),
        )

    async def get_provider_list(
        self, page_number: int, page_size: int, provider: Optional[str]
    ) -> Dict[str, object]:
        if provider:
            df = await self._select(
                """
                SELECT *
                FROM view_smartcrop_providerlist_total
                WHERE provider ILIKE :provider
                ORDER BY provider
                """,
                {"provider": f"%{provider}%"},
            )
        else:
            df = await self._select("SELECT * FROM view_smartcrop_providerlist_total ORDER BY provider")

        records = [Providers(**row) for row in self._records(df)]
        total_count = len(records)
        total_pages = math.ceil(total_count / page_size) if page_size else 1
        start = (page_number - 1) * page_size
        end = start + page_size
        page_items = records[start:end]

        logger.log_agnostic(
            level="INFO",
            message=(
                "Provider list retrieved | "
                f"page_number={page_number}, page_size={page_size}"
            ),
        )

        return {
            "items": [item.model_dump() for item in page_items],
            "page_number": page_number,
            "page_size": page_size,
            "total_pages": total_pages,
            "total_records": total_count,
        }


class RoleService(BaseService):
    """Role management including QA disable guard rails."""

    async def create(self, role: str) -> bool:
        await self._execute(
            """
            INSERT INTO smartcrop_role (role, datecreated, datemodified, modifiedby)
            VALUES (:role, NOW(), NOW(), 0)
            """,
            {"role": role},
        )
        return True

    async def delete(self, role: str) -> bool:
        await self._execute("DELETE FROM smartcrop_role WHERE role = :role", {"role": role})
        return True

    async def update(self, existing_role: str, updated_role: str) -> bool:
        await self._execute(
            """
            UPDATE smartcrop_role
            SET role = :updated, datemodified = NOW()
            WHERE role = :existing
            """,
            {"updated": updated_role, "existing": existing_role},
        )
        return True

    async def get(self) -> List[dict]:
        df = await self._select(
            """
            SELECT role, status, datecreated, datemodified, modifiedby
            FROM smartcrop_role
            WHERE COALESCE(status, '') <> 'active'
            ORDER BY role
            """
        )
        return [Role(role=row["role"]).model_dump() for row in self._records(df)]

    async def qc_disable(self, status: str) -> dict:
        if status.lower() == "active":
            in_progress = self._records(
                await self._select(
                    """
                    SELECT id
                    FROM smartcrop_programimage
                    WHERE (status = :qa AND currentstate = :state_inprogress)
                       OR status = :status_completed
                    LIMIT 1
                    """,
                    {
                        "qa": Status.QA.value,
                        "state_inprogress": CurrentState.IN_PROGRESS.value,
                        "status_completed": Status.COMPLETED.value,
                    },
                )
            )
            if in_progress:
                return QCdisable(
                    status="Failed",
                    message="QA queue disable cannot be done since PID is in progress (or) PID approved",
                ).model_dump()

        await self._execute(
            """
            UPDATE smartcrop_role
            SET status = :status,
                datemodified = NOW()
            WHERE role = 'qa'
            """,
            {"status": status},
        )
        message = "QA disabled successfully" if status.lower() == "active" else "QA enabled successfully"
        return QCdisable(status="Success", message=message).model_dump()

    async def qc_disable_status(self) -> str:
        df = await self._select(
            """
            SELECT status
            FROM smartcrop_role
            WHERE LOWER(role) = 'qa'
            LIMIT 1
            """
        )
        record = self._records(df)
        return record[0].get("status", "inactive") if record else "inactive"


class RuleService(BaseService):
    """CRUD operations for smartcrop rules."""

    async def create(self, rule: RuleModel) -> bool:
        await self._execute(
            """
            INSERT INTO smartcrop_rule (status, isactive, percentage, datecreated, datemodified, modifiedby)
            VALUES (:status, 1, :percentage, NOW(), NOW(), 0)
            """,
            {"status": rule.status, "percentage": rule.percentage},
        )
        return True

    async def delete(self, rule: RuleModel) -> bool:
        await self._execute(
            """
            UPDATE smartcrop_rule
            SET isactive = 0, datemodified = NOW(), modifiedby = 0
            WHERE id = :id
            """,
            {"id": rule.id},
        )
        return True

    async def update(self, rule: RuleModel) -> bool:
        await self._execute(
            """
            UPDATE smartcrop_rule
            SET status = :status,
                percentage = :percentage,
                isactive = :isactive,
                datemodified = NOW(),
                modifiedby = 0
            WHERE id = :id
            """,
            {
                "status": rule.status,
                "percentage": rule.percentage,
                "isactive": rule.isactive,
                "id": rule.id,
            },
        )
        return True

    async def get(self) -> List[dict]:
        df = await self._select(
            "SELECT id, percentage, status, isactive FROM smartcrop_rule WHERE isactive = 1"
        )
        return [RuleModel(**row).model_dump() for row in self._records(df)]


class LookupService(BaseService):
    """Lookup endpoints for image type, language, and reject reason lists."""

    async def get_image_type_lookup(self) -> List[dict]:
        df = await self._select("SELECT id, title FROM smartcrop_imagetype_lookup ORDER BY id")
        logger.log_agnostic(level="INFO", message="Image type lookup retrieved")
        return self._records(df)

    async def get_image_language_lookup(self) -> List[dict]:
        df = await self._select("SELECT id, title FROM smartcrop_imagelanguage_lookup ORDER BY id")
        logger.log_agnostic(level="INFO", message="Image language lookup retrieved")
        return self._records(df)

    async def get_reject_reason_lookup(self) -> List[dict]:
        df = await self._select("SELECT id, reason FROM smartcrop_rejectreason_lookup ORDER BY id")
        logger.log_agnostic(level="INFO", message="Reject reason lookup retrieved")
        return self._records(df)


class ReportService(BaseService):
    """Reporting services for cropped image activity."""

    async def get_cropped_image_report(
        self,
        page_number: int,
        page_size: int,
        user_type_id: int,
        status_id: int,
        program_id: int,
        reject_reason_id: int,
        search_text: Optional[str],
        start_datetime: datetime,
        end_datetime: datetime,
    ) -> Dict[str, object]:
        df = await self._select(
            """
            SELECT *
            FROM public.fncroppedimagereports(
                :page_number,
                :page_size,
                :user_type_id,
                :status_id,
                :program_id,
                :reject_reason_id,
                :start_date,
                :end_date,
                :search_text
            )
            """,
            {
                "page_number": page_number,
                "page_size": page_size,
                "user_type_id": user_type_id,
                "status_id": status_id,
                "program_id": program_id,
                "reject_reason_id": reject_reason_id,
                "start_date": start_datetime,
                "end_date": end_datetime,
                "search_text": search_text,
            },
        )
        records = [CroppedImageReport(**row).model_dump() for row in self._records(df)]
        total_count = len(records)
        total_pages = math.ceil(total_count / page_size) if page_size else 1
        return {
            "items": records,
            "current_page": page_number,
            "page_size": page_size,
            "total_pages": total_pages,
            "total_count": total_count,
        }

    async def download_cropped_image_report(
        self,
        user_type_id: int,
        status_id: int,
        program_id: int,
        reject_reason_id: int,
        search_text: Optional[str],
        start_datetime: datetime,
        end_datetime: datetime,
    ) -> List[dict]:
        df = await self._select(
            """
            SELECT *
            FROM public.fncroppedimagereports(
                1,
                1000000,
                :user_type_id,
                :status_id,
                :program_id,
                :reject_reason_id,
                :start_date,
                :end_date,
                :search_text
            )
            """,
            {
                "user_type_id": user_type_id,
                "status_id": status_id,
                "program_id": program_id,
                "reject_reason_id": reject_reason_id,
                "start_date": start_datetime,
                "end_date": end_datetime,
                "search_text": search_text,
            },
        )
        return [CroppedImageReport(**row).model_dump() for row in self._records(df)]


class UserService(BaseService):
    """User CRUD and authentication logic."""

    async def register_async(self, user: dict) -> dict:
        record = User(**user)
        if not record.user_name:
            return {"success": False, "message": "Username is required"}

        existing = self._records(
            await self._select(
                """
                SELECT id
                FROM smartcrop_user
                WHERE username = :username AND isactive = 1
                """,
                {"username": record.user_name},
            )
        )
        if existing:
            return {"success": False, "message": "User already exists"}

        password_hash, salt = self._encrypt_password(record.password or "")
        role_id = await self._role_id_from_name(record.user_role)

        await self._execute(
            """
            INSERT INTO smartcrop_user (
                username,
                password,
                roleid,
                datecreated,
                datemodified,
                modifiedby,
                "firstName",
                "lastName",
                "storedSalt",
                isactive,
                email
            )
            VALUES (
                :username,
                :password,
                :role_id,
                NOW(),
                NOW(),
                0,
                :first_name,
                :last_name,
                :salt,
                1,
                :email
            )
            """,
            {
                "username": record.user_name,
                "password": password_hash,
                "role_id": role_id,
                "first_name": record.first_name,
                "last_name": record.last_name,
                "salt": salt,
                "email": record.email,
            },
        )
        return {"success": True}

    async def update_async(self, user: dict) -> dict:
        record = User(**user)
        role_id = await self._role_id_from_name(record.user_role)
        params = {
            "username": record.user_name,
            "first_name": record.first_name,
            "last_name": record.last_name,
            "role_id": role_id,
            "is_active": record.is_active or 1,
        }
        password_clause = ""
        if record.password:
            password_hash, salt = self._encrypt_password(record.password)
            password_clause = ', password = :password, "storedSalt" = :salt'
            params.update({"password": password_hash, "salt": salt})

        await self._execute(
            f"""
            UPDATE smartcrop_user
            SET "firstName" = :first_name,
                "lastName" = :last_name,
                roleid = :role_id,
                isactive = :is_active,
                datemodified = NOW()
                {password_clause}
            WHERE username = :username
            """,
            params,
        )
        return {"success": True}

    async def update_password_async(self, user: dict) -> dict:
        record = User(**user)
        password_hash, salt = self._encrypt_password(record.password or "")
        await self._execute(
            """
            UPDATE smartcrop_user
            SET password = :password,
                "storedSalt" = :salt,
                datemodified = NOW()
            WHERE email = :email
            """,
            {"password": password_hash, "salt": salt, "email": record.email},
        )
        return {"success": True}

    async def get_user_info_async(self, login: dict) -> Optional[dict]:
        record = Login(**login)
        df = await self._select(
            """
            SELECT u.id,
                   u.username,
                   u."firstName",
                   u."lastName",
                   u.email,
                   u.roleid,
                   r.role
            FROM smartcrop_user u
            JOIN smartcrop_role r ON r.id = u.roleid
            WHERE u.email = :email_id
              AND u.roleid = COALESCE(:role_id, u.roleid)
              AND u.isactive = 1
            LIMIT 1
            """,
            {"email_id": record.email_id, "role_id": record.role_id},
        )
        rows = self._records(df)
        if not rows:
            return None

        row = rows[0]
        token = base64.urlsafe_b64encode(f"{row['id']}:{_utc_now().timestamp()}".encode()).decode()
        return {
            "UserId": row["id"],
            "UserName": row["username"],
            "FirstName": row["firstName"],
            "LastName": row["lastName"],
            "Email": row["email"],
            "UserRole": row["role"],
            "Token": token,
        }

    async def get_user_role_details(self, email_id: str) -> Optional[List[dict]]:
        df = await self._select(
            """
            SELECT r.roleid, r.role
            FROM smartcrop_user u
            JOIN smartcrop_role r ON r.id = u.roleid
            WHERE u.email = :email
              AND COALESCE(r.status, '') <> 'active'
            """,
            {"email": email_id},
        )
        records = self._records(df)
        if not records:
            return None
        return [{"UserRole": row["role"], "RoleId": row["roleid"]} for row in records]

    async def get_all_async(self) -> List[dict]:
        df = await self._select(
            """
            SELECT u.username,
                   u."firstName",
                   u."lastName",
                   u.email,
                   u.isactive,
                   r.role
            FROM smartcrop_user u
            JOIN smartcrop_role r ON r.id = u.roleid
            ORDER BY u.username
            """
        )
        return self._records(df)

    async def delete_async(self, username: str) -> bool:
        await self._execute(
            """
            UPDATE smartcrop_user
            SET isactive = 0, datemodified = NOW()
            WHERE username = :username
            """,
            {"username": username},
        )
        return True

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _encrypt_password(password: str) -> tuple[str, str]:
        salt_bytes = base64.urlsafe_b64encode(base64.b64encode(_utc_now().isoformat().encode()))
        hash_bytes = base64.b64encode(password.encode() + salt_bytes)
        return hash_bytes.decode(), salt_bytes.decode()

    async def _role_id_from_name(self, role_name: Optional[str]) -> Optional[int]:
        if not role_name:
            return None
        df = await self._select("SELECT id FROM smartcrop_role WHERE role = :role LIMIT 1", {"role": role_name})
        rows = self._records(df)
        return rows[0]["id"] if rows else None
