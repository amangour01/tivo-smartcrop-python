"""API handlers to trigger SmartCrop Filewatcher ingestion."""

from fastapi import APIRouter, Query
from src.core.log import logger
from ..core.file_service import FileService
from ..core.downloaders import S3Downloader, SFTPDownloader


router = APIRouter(prefix="/filewatcher", tags=["SmartCrop Filewatcher"])


@router.post("/run-local")
async def run_local(folder_path: str = Query(..., description="Local folder path to process")) -> dict:
    """Trigger local-folder ingestion akin to .NET FileService.ProcessExcel.

    Args:
        folder_path: Local directory containing Excel files to ingest.

    Returns:
        dict: status message
    """
    fs = FileService()
    ok = await fs.run_local_folder(folder_path)
    if ok:
        return {"status": "success"}
    return {"status": "failed"}


@router.post("/download-s3")
async def download_s3() -> dict:
    """Download eligible Excel files from S3 sources into local processing dir."""
    dl = S3Downloader()
    ok = dl.download()
    return {"status": "success" if ok else "no_files"}


@router.post("/download-sftp")
async def download_sftp() -> dict:
    """Download eligible Excel files from SFTP sources into local processing dir."""
    dl = SFTPDownloader()
    ok = dl.download()
    return {"status": "success" if ok else "no_files"}
