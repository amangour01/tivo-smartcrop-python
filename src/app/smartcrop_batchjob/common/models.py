"""Data models used by the SmartCrop batch job."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(slots=True)
class OutputFileRow:
    """Represents a single CSV row emitted by the batch job."""

    image_file_path: str
    image_file_name: str
    image_type: str
    image_type_id: str
    rights_id: str
    link_object_id: str
    link_object_name: str
    link_object_type: str
    image_notes: str
    is_home_team: str = ""
    provider_id: str = ""
    cosmo_parent_image_id: str = ""
    parent_image_file_path: str = ""
    child_image_aspect_ratio_id: str = ""
    child_file_crop_left: str = ""
    child_file_crop_top: str = ""
    child_alteration_type_id: str = ""
    image_language: str = ""
    image_id: Optional[int] = None


@dataclass(slots=True)
class BatchJobConfig:
    """Typed view over batch job configuration."""

    local_directory: str
    download_csv_file_name: str
    rows_restriction: int
    s3_access: bool
    is_proxy: bool
    origin_base_url: str
    rewrite_base_url: str
    view_name: str
    programimage_table: str
    aspectratio_table: str
    imagetype_table: str
    role_table: str
