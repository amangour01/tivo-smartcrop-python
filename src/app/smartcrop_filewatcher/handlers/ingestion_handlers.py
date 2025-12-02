"""API handlers to trigger SmartCrop Filewatcher ingestion."""

from fastapi import APIRouter, HTTPException, Query
from src.core.log import logger
from ..core.file_service import FileService
from ..core.downloaders import S3Downloader, SFTPDownloader


router = APIRouter(prefix="/filewatcher", tags=["SmartCrop Filewatcher"])


@router.post("/run-local")
async def run_local(folder_path: str = Query(..., description="Local folder path to process")) -> dict:
    """Trigger local-folder ingestion akin to .NET FileService.ProcessExcel."""
    fs = FileService()
    try:
        result = await fs.run_local_folder(folder_path)
    except Exception as exc:  # noqa: BLE001
        message = f"Failed to process local folder: {exc}"
        logger.log_agnostic("ERROR", message)
        raise HTTPException(
            status_code=500,
            detail={"status": "error", "message": message, "data": {}},
        ) from exc

    if result.get("status") == "error":
        raise HTTPException(status_code=500, detail=result)
    return result


@router.post("/download-s3")
async def download_s3() -> dict:
    """Download eligible Excel files from S3 sources into local processing dir."""
    dl = S3Downloader()
    try:
        result = dl.download()
    except Exception as exc:  # noqa: BLE001
        message = f"S3 download failed: {exc}"
        logger.log_agnostic("ERROR", message)
        raise HTTPException(
            status_code=500,
            detail={"status": "error", "message": message, "data": {}},
        ) from exc

    if result.get("status") == "error":
        raise HTTPException(status_code=500, detail=result)
    return result


@router.post("/download-sftp")
async def download_sftp() -> dict:
    """Download eligible Excel files from SFTP sources into local processing dir.
        Reads all the files inside ftp input foler, skips non-excel files and check whether file exists in smartcrop_uploadfiles table,
        if not exists, download the file to local folder and insert a new record to smartcrop_uploadfiles table.
        Returns True if any file is downloaded, otherwise False.
    """
    dl = SFTPDownloader()
    try:
        result = dl.download()
    except Exception as exc:  # noqa: BLE001
        message = f"SFTP download failed: {exc}"
        logger.log_agnostic("ERROR", message)
        raise HTTPException(
            status_code=500,
            detail={"status": "error", "message": message, "data": {}},
        ) from exc

    if result.get("status") == "error":
        raise HTTPException(status_code=500, detail=result)
    return result
