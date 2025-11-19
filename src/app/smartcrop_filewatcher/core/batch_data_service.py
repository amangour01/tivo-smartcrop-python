"""Business logic for transforming DB rows into SmartCrop batch output."""

from __future__ import annotations

import os
import re
from dataclasses import asdict
from typing import List
from uuid import uuid4

import pandas as pd
from src.core.log import logger

from ..common.models import OutputFileModel
from .batch_data_access import BatchDataAccess
from .batch_job_config import BatchJobSettings


class BatchDataService:
    """Translate query results into OutputFileModel instances."""

    def __init__(
        self,
        data_access: BatchDataAccess | None = None,
        settings: BatchJobSettings | None = None,
    ) -> None:
        """Initialise the data service with dependencies.

        Args:
            data_access: Data access abstraction for database queries.
            settings: Batch job configuration.
        """
        self.settings = settings or BatchJobSettings.load()
        self.data_access = data_access or BatchDataAccess(self.settings)

    async def read_data(self) -> List[OutputFileModel]:
        """Fetch and transform records ready for CSV export.

        Returns:
            list[OutputFileModel]: Collection mirroring the .NET OutputFileModel.
        """
        dataframe = self.data_access.get_batch_output_list()
        if dataframe is None or dataframe.empty:
            logger.log_agnostic("INFO", "No pending SmartCrop batch rows detected")
            return []

        models: List[OutputFileModel] = []
        for _, row in dataframe.iterrows():
            models.append(self._hydrate_model(row.to_dict()))

        logger.log_agnostic(
            "INFO",
            f"Prepared {len(models)} SmartCrop batch rows for export",
        )
        return models

    def update_file_name(self, file_name: str, image_ids: List[int]) -> bool:
        """Persist the exported file name against processed images.

        Args:
            file_name (str): Name of the generated CSV file.
            image_ids (List[int]): List of processed image identifiers.

        Returns:
            bool: True if the update succeeds.
        """
        return self.data_access.save_file_name(file_name, image_ids)

    def _hydrate_model(self, row: dict) -> OutputFileModel:
        """Convert a table row into an OutputFileModel.

        Args:
            row (dict): Raw row dictionary from the output view.

        Returns:
            OutputFileModel: Populated dataclass instance.
        """
        s3_url = str(row.get("aspectsimageurl") or "")
        if self.settings.origin_base_url and self.settings.rewrite_base_url:
            image_file_path = s3_url.replace(
                self.settings.origin_base_url,
                self.settings.rewrite_base_url,
            )
        else:
            image_file_path = s3_url

        raw_file_name = (row.get("image_file_name") or "").strip()
        filename = self._normalise_filename(raw_file_name)

        image_type_value = row.get("image_type_id")
        image_type_id = None if pd.isna(image_type_value) else image_type_value
        image_type_name = row.get("imagetype")
        image_id_value = row.get("imageid")
        image_id = None if pd.isna(image_id_value) else int(image_id_value)
        link_object_id_value = row.get("link_object_id")
        link_object_id = None if pd.isna(link_object_id_value) else int(link_object_id_value)

        if str(image_type_id) == "0" and image_id is not None and link_object_id is not None:
            lookup = self.data_access.get_image_type_id_and_update_program(
                image_id,
                link_object_id,
            )
            if lookup:
                image_type_id = lookup[0]
                image_type_name = lookup[1] or image_type_name

        rights_id_value = row.get("rights_id")
        rights_id = None if pd.isna(rights_id_value) else int(rights_id_value)

        model = OutputFileModel(
            image_file_path=image_file_path,
            image_file_name=filename or raw_file_name,
            image_type=image_type_name,
            image_type_id=str(image_type_id) if image_type_id is not None else None,
            rights_id=str(rights_id) if rights_id is not None else None,
            link_object_id=str(link_object_id) if link_object_id is not None else None,
            link_object_name=str(row.get("link_object_name") or ""),
            link_object_type="Program",
            image_notes=str(row.get("image_notes") or "Images sourced by Straive"),
            is_home_team="",
            provider_id="",
            cosmo_parent_image_id="",
            parent_image_file_path="",
            child_image_aspect_ratio_id="",
            child_file_crop_left="",
            child_file_crop_top="",
            child_alteration_type_id="",
            image_alteration="",
            image_language=str(row.get("imagelanguage") or ""),
            image_id=image_id,
        )

        return model

    @staticmethod
    def serialise(models: List[OutputFileModel]) -> List[dict]:
        """Return the models as dictionaries ready for CSV writing.

        Args:
            models (List[OutputFileModel]): Collection of manifest rows.

        Returns:
            List[dict]: Serializable form with None values replaced by empty strings.
        """
        payload = []
        for model in models:
            data = asdict(model)
            data.pop("image_id", None)
            payload.append({k: ("" if v is None else v) for k, v in data.items()})
        return payload

    @staticmethod
    def _normalise_filename(raw_file_name: str) -> str:
        """Create a unique, slugified filename similar to .NET implementation.

        Args:
            raw_file_name (str): Original filename.

        Returns:
            str: Normalised filename with a unique suffix.
        """
        if not raw_file_name:
            return ""
        name, extension = os.path.splitext(raw_file_name)
        name = re.sub(r"\s+", "_", name)
        unique_suffix = uuid4().hex[16:]
        return f"{name}_{unique_suffix}{extension}"
