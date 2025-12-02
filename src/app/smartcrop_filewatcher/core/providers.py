"""Provider-specific Excel readers translated from .NET services.

Each provider implements a `read_excel(file_path, file_name, provider_name)`
that returns a list of InputFileModel records.
"""

from __future__ import annotations

from typing import List
from datetime import datetime
from src.core.log import logger
from .typing_aliases import InputList
from ..common.models import InputFileModel
from ..utils.excel_utils import read_excel_as_dataframe, get_column_value
from ..common.constants import IMAGE_NOTES_DEFAULT, RIGHTS_NAME_DEFAULT


class BaseProvider:
    """Base provider with shared helpers."""

    def read_excel(self, file_path: str, file_name: str, provider_name: str) -> InputList:
        raise NotImplementedError


class PressSiteProvider(BaseProvider):
    """Parser for PressSite-style spreadsheets."""

    def read_excel(self, file_path: str, file_name: str, provider_name: str) -> InputList:
        try:
            logger.log_agnostic("INFO", "Start reading pressite file data.")
            df = read_excel_as_dataframe(file_path)
            records: List[InputFileModel] = []
            for _, row in df.iterrows():
                rec = InputFileModel(
                    filename=file_name,
                    projectname=provider_name,
                    source_id=str(get_column_value(row, "source_id") or "") or None,
                    source_type=str(get_column_value(row, "source_type") or "") or None,
                    source_name=str(get_column_value(row, "Source_Name") or "") or None,
                    rights_id=str(get_column_value(row, "rights_id") or "") or None,
                    rights_name=str(get_column_value(row, "Rights_Name") or "") or None,
                    prog_status=str(get_column_value(row, "prog_status") or "") or None,
                    program_id=str(get_column_value(row, "link_object_id") or "") or None,
                    parent_program_id=str(get_column_value(row, "Parent_Program_ID") or "") or None,
                    # series_id=str(get_column_value(row, "Series_ID") or "") or None,
                    master_title=str(get_column_value(row, "master_title") or "") or None,
                    parent_master_title=str(get_column_value(row, "Parent_Master_Title") or "") or None,
                    episode_title=str(get_column_value(row, "Episode_Title") or "") or None,
                    firstairing=str(get_column_value(row, "first_airing") or "") or None,
                    pt_ind=str(get_column_value(row, "PT_Ind") or "") or None,
                    duration=str(get_column_value(row, "duration") or "") or None,
                    program_type=str(get_column_value(row, "Program_Type") or "") or None,
                    category=str(get_column_value(row, "Category") or "") or None,
                    special=str(get_column_value(row, "special") or "") or None,
                    hotlist2=str(get_column_value(row, "hotlist2") or "") or None,
                    high_profile_content2=str(get_column_value(row, "high_profile_content2") or "") or None,
                    language=str(get_column_value(row, "Language") or "") or None,
                    image_count=str(get_column_value(row, "Image_Count") or "") or None,
                    image_count_outside_ar=str(get_column_value(row, "Image_Count_Outside_AR") or "")
                    or None,
                    all_images=str(get_column_value(row, "All_Images") or "") or None,
                    matching_sm_images=str(get_column_value(row, "Matching_SM_Images") or "") or None,
                    matching_sm_images_outside_ar=str(
                        get_column_value(row, "Matching_SM_Images_Outside_AR") or ""
                    )
                    or None,
                    all_sm_images=str(get_column_value(row, "All_SM_Images") or "") or None,
                    variant_parent_image_yn2=str(
                        get_column_value(row, "variant_parent_image_yn2") or ""
                    )
                    or None,
                    text_1_1=str(get_column_value(row, "text_1_1") or "") or None,
                    text_2_1=str(get_column_value(row, "text_2_1") or "") or None,
                    text_2_3=str(get_column_value(row, "text_2_3") or "") or None,
                    text_3_4=str(get_column_value(row, "text_3_4") or "") or None,
                    text_4_3=str(get_column_value(row, "text_4_3") or "") or None,
                    text_16_9=str(get_column_value(row, "text_16_9") or "") or None,
                    textless_1_1=str(get_column_value(row, "textless_1_1") or "") or None,
                    textless_2_1=str(get_column_value(row, "textless_2_1") or "") or None,
                    textless_2_3=str(get_column_value(row, "textless_2_3") or "") or None,
                    textless_3_4=str(get_column_value(row, "textless_3_4") or "") or None,
                    textless_4_3=str(get_column_value(row, "textless_4_3") or "") or None,
                    textless_16_9=str(get_column_value(row, "textless_16_9") or "") or None,
                    episodic_2_3=str(get_column_value(row, "episodic_2_3") or "") or None,
                    episodic_3_4=str(get_column_value(row, "episodic_3_4") or "") or None,
                    episodic_4_3=str(get_column_value(row, "episodic_4_3") or "") or None,
                    episodic_16_9=str(get_column_value(row, "episodic_16_9") or "") or None,
                    image_file_name=str(get_column_value(row, "image_file_name") or "") or None,
                    image_url=str(get_column_value(row, "image_url") or "") or None,
                )
                records.append(rec)
            logger.log_agnostic("INFO", "Successfully read pressite file data.")
            return records
        except Exception as e:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"PressSite file error: {e}")
            return []


class TMDBProvider(BaseProvider):
    """Parser for TMDB-style spreadsheets (same mapping as PressSite)."""

    def read_excel(self, file_path: str, file_name: str, provider_name: str) -> InputList:
        try:
            logger.log_agnostic("INFO", "Start reading TMDB file data.")
            # TMDB mapping is same as PressSite in C#
            return PressSiteProvider().read_excel(file_path, file_name, provider_name)
        except Exception as e:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"TMDB file error: {e}")
            return []


class SlingProvider(BaseProvider):
    """Parser for Sling spreadsheets."""

    def read_excel(self, file_path: str, file_name: str, provider_name: str) -> InputList:
        try:
            logger.log_agnostic("INFO", f"Start reading sling file {file_name} data.")
            df = read_excel_as_dataframe(file_path)
            records: List[InputFileModel] = []
            for _, row in df.iterrows():
                rec = InputFileModel(
                    filename=file_name,
                    projectname=provider_name,
                    image_file_name=str(get_column_value(row, "image_file_name") or "") or None,
                    image_url=str(get_column_value(row, "image_file_path") or "") or None,
                    image_type=str(get_column_value(row, "image_type") or "") or None,
                    image_type_id=str(get_column_value(row, "image_type_id") or "") or None,
                    rights_id=str(get_column_value(row, "rights_id") or "") or None,
                    link_object_type=str(get_column_value(row, "link_object_type") or "") or None,
                    master_title=str(get_column_value(row, "link_object_name") or "") or None,
                    program_id=str(get_column_value(row, "link_object_id") or "") or None,
                    rights_name=str(get_column_value(row, "rights_name") or "") or None,
                    image_notes=str(get_column_value(row, "image_notes")) or IMAGE_NOTES_DEFAULT,
                )
                records.append(rec)
            logger.log_agnostic("INFO", "Successfully read sling file data.")
            return records
        except Exception as e:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"Sling file error: {e}")
            return []


class EmailProvider(BaseProvider):
    """Parser for Email spreadsheets."""

    def read_excel(self, file_path: str, file_name: str, provider_name: str) -> InputList:
        try:
            logger.log_agnostic("INFO", "Start reading email file data.")
            df = read_excel_as_dataframe(file_path)
            records: List[InputFileModel] = []
            for _, row in df.iterrows():
                rec = InputFileModel(
                    filename=file_name,
                    projectname=provider_name,
                    sk=str(get_column_value(row, "sk") or "") or None,
                    roviid=str(get_column_value(row, "Rovi ID") or "") or None,
                    program_id=str(get_column_value(row, "COSMO ID") or "") or None,
                    rights_id=str(get_column_value(row, "rights_id") or "") or None,
                    emailid_primary=str(get_column_value(row, "EMAIL ID (PRIMARY)") or "") or None,
                    emailid_secondary=str(get_column_value(row, "EMAIL ID (SECONDARY)") or "") or None,
                    master_title=str(get_column_value(row, "PROGRAM TITLE") or "") or None,
                    episode_title=str(get_column_value(row, "EPISODE TITLE") or "") or None,
                    episode_number=str(get_column_value(row, "EPISODE NUMBER") or "") or None,
                    program_type=str(get_column_value(row, "PROGRAM TYPE") or "") or None,
                    source_name=str(get_column_value(row, "SOURCE") or "") or None,
                    language=str(get_column_value(row, "LANGUAGE") or "") or None,
                    subject=str(get_column_value(row, "Subject") or "") or None,
                    image_file_name=str(get_column_value(row, "Image File Name") or "") or None,
                    image_url=str(get_column_value(row, "Image URL") or "") or None,
                    datecreated=str(get_column_value(row, "DATE CREATED") or "") or None,
                    rights_name=(
                        str(get_column_value(row, "Rights Name") or RIGHTS_NAME_DEFAULT)
                    ),
                    image_notes=str(get_column_value(row, "image_notes")) or IMAGE_NOTES_DEFAULT,
                )
                records.append(rec)
            logger.log_agnostic("INFO", "Successfully read email file data.")
            return records
        except Exception as e:  # noqa: BLE001
            logger.log_agnostic("ERROR", f"Email file error: {e}")
            return []
