"""Report endpoints for SmartCrop.

Mirrors .NET ReportController endpoints for reporting and export.
"""

from __future__ import annotations

from datetime import datetime
from io import BytesIO
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from openpyxl import Workbook

from src.app.smartcrop.common.models import CroppedImageReport, PagedResponse, ResponseModel
from src.app.smartcrop.core.services import ReportService
from src.common.responses import CustomJSONResponse
from src.core.log import logger

router = APIRouter(prefix="/report", tags=["Report"])


def get_report_service() -> ReportService:
    """Dependency provider for ReportService."""

    return ReportService()


@router.get("/CroppedImageReport", response_class=CustomJSONResponse)
async def cropped_image_report(
    pageNumber: int,
    pageSize: int,
    userTypeId: int,
    statusId: int,
    programId: int,
    rejectReasonId: int,
    searchText: str | None = None,
    startDateTime: str | None = None,
    endDateTime: str | None = None,
    svc: ReportService = Depends(get_report_service),
) -> CustomJSONResponse:
    """Return paginated cropped image report."""

    start = datetime.fromisoformat(startDateTime) if startDateTime else datetime.utcnow()
    end = datetime.fromisoformat(endDateTime) if endDateTime else datetime.utcnow()

    logger.log_agnostic(
        level="INFO",
        message=(
            "Received CroppedImageReport request | "
            f"page_number={pageNumber}, page_size={pageSize}, "
            f"user_type_id={userTypeId}, status_id={statusId}, program_id={programId}, "
            f"reject_reason_id={rejectReasonId}, has_search={bool(searchText)}"
        ),
    )
    try:
        data = await svc.get_cropped_image_report(
            page_number=pageNumber,
            page_size=pageSize,
            user_type_id=userTypeId,
            status_id=statusId,
            program_id=programId,
            reject_reason_id=rejectReasonId,
            search_text=searchText,
            start_datetime=start,
            end_datetime=end,
        )
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "CroppedImageReport retrieval failed | "
                f"page_number={pageNumber}, page_size={pageSize}, user_type_id={userTypeId}, "
                f"status_id={statusId}, program_id={programId}, reject_reason_id={rejectReasonId}, "
                f"error={exc}"
            ),
        )
        raise
    returned_count = len(data.get("items", [])) if isinstance(data, dict) else None
    logger.log_agnostic(
        level="INFO",
        message=(
            "CroppedImageReport retrieval succeeded | "
            f"page_number={pageNumber}, page_size={pageSize}, returned_count={returned_count}"
        ),
    )
    return CustomJSONResponse(ResponseModel(data=data).model_dump())


@router.get("/CroppedImageReportDownLoad")
async def cropped_image_report_download(
    userTypeId: int,
    statusId: int,
    programId: int,
    rejectReasonId: int,
    searchText: str | None = None,
    startDateTime: str | None = None,
    endDateTime: str | None = None,
    svc: ReportService = Depends(get_report_service),
) -> StreamingResponse:
    """Export report to a dummy Excel file stream placeholder."""

    start = datetime.fromisoformat(startDateTime) if startDateTime else datetime.utcnow()
    end = datetime.fromisoformat(endDateTime) if endDateTime else datetime.utcnow()
    logger.log_agnostic(
        level="INFO",
        message=(
            "Received CroppedImageReport download request | "
            f"user_type_id={userTypeId}, status_id={statusId}, program_id={programId}, "
            f"reject_reason_id={rejectReasonId}, has_search={bool(searchText)}"
        ),
    )
    try:
        rows = await svc.download_cropped_image_report(
            user_type_id=userTypeId,
            status_id=statusId,
            program_id=programId,
            reject_reason_id=rejectReasonId,
            search_text=searchText,
            start_datetime=start,
            end_datetime=end,
        )
    except Exception as exc:  # noqa: BLE001
        logger.log_agnostic(
            level="ERROR",
            message=(
                "CroppedImageReport download failed | "
                f"user_type_id={userTypeId}, status_id={statusId}, program_id={programId}, "
                f"reject_reason_id={rejectReasonId}, error={exc}"
            ),
        )
        raise

    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "CroppedImageReport"

    headers = [
        "ProgramId",
        "ProgramType",
        "ImageType",
        "ImageLanguage",
        "ImageUrl",
        "FirstName",
        "LastName",
        "UserType",
        "Status",
        "RightId",
        "RightName",
        "RejectReason",
        "DateUpdated",
    ]
    worksheet.append(headers)

    for row in rows:
        worksheet.append(
            [
                row.get("programid"),
                row.get("programtype"),
                row.get("imagetype"),
                row.get("imagelanguage"),
                row.get("imageurl"),
                row.get("firstname"),
                row.get("lastname"),
                row.get("usertype"),
                row.get("status"),
                row.get("rightid"),
                row.get("rightname"),
                row.get("rejectreason"),
                row.get("dateupdated"),
            ]
        )

    buffer = BytesIO()
    workbook.save(buffer)
    buffer.seek(0)

    logger.log_agnostic(
        level="INFO",
        message=f"Prepared CroppedImageReport download | row_count={len(rows)}",
    )

    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=report.xlsx"},
    )
