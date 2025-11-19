"""Data service for persisting parsed rows to PostgreSQL.

Translates the .NET DataService and DataAccess responsibilities into
operations that insert into `inputfiles` and derive rows for `programimage`.
"""

from __future__ import annotations

from typing import List, Tuple
import pandas as pd
from datetime import datetime
from src.core.log import logger
from src.db.postgresql.postgresql import postgresql_obj__xperi_db as pg
from ..common.models import InputFileModel


class DataService:
    """Persist InputFileModel data into database tables."""

    INPUTFILES_TABLE = "smartcrop_inputfiles"
    PROGRAMIMAGE_TABLE = "smartcrop_programimage"

    def save_data(self, records: List[InputFileModel]) -> Tuple[bool, dict]:
        """Save input rows then create programimage rows, similar to .NET flow.

        Args:
            records: Parsed records

        Returns:
            (ok, details) tuple
        """
        if not records:
            return True, {"message": "no records"}

        try:
            # Convert InputFileModel list to DataFrame, matching DB columns
            df_input = pd.DataFrame([vars(r) for r in records])

            # Drop fields that are not present on smartcrop_inputfiles (legacy .NET artifact)
            # df_input = df_input.drop(columns=["currentstate"], errors="ignore")

            # Coerce numeric columns similar to .NET conversions
            int_cols_default_minus1 = [
                # "rights_id",
                "source_id",
                # "program_id",
                "parent_program_id",
            ]
            int_cols_default_zero = [
                "duration",
                "image_count",
                "image_count_outside_ar",
                "all_images",
                "all_sm_images",
                "matching_sm_images",
                "matching_sm_images_outside_ar",
                "text_1_1",
                "text_2_1",
                "text_2_3",
                "text_3_4",
                "text_4_3",
                "text_16_9",
                "textless_1_1",
                "textless_2_1",
                "textless_2_3",
                "textless_3_4",
                "textless_4_3",
                "textless_16_9",
                "episodic_2_3",
                "episodic_3_4",
                "episodic_4_3",
                "episodic_16_9",
                "status",
                "createdby",
                "modifiedby",
            ]

            for col in int_cols_default_minus1:
                if col in df_input.columns:
                    # Convert data type of each column to numeric, fill NaN with -1 for non integer values, convert to int64
                    df_input[col] = pd.to_numeric(df_input[col], errors="coerce").fillna(-1).astype("int64")
            for col in int_cols_default_zero:
                if col in df_input.columns:
                    df_input[col] = pd.to_numeric(df_input[col], errors="coerce").fillna(0).astype("int64")

            ok, msg = pg.insert_records(
                dataframe=df_input,
                table_name=self.INPUTFILES_TABLE,
                chunk_size=10000,
                max_retries=3,
            )
            if not ok:
                return ok, msg

            # Derive programimage rows using a lightweight query back to DB
            # that mirrors the C# selection of inputfiles not yet linked in programimage.
            select_query = """
                SELECT i.id as inputfileref,
                       i.rights_id,
                       i.source_id,
                       i.program_id as link_object_id,
                       i.master_title as link_object_name,
                       i.image_file_name,
                       i.image_url as image_file_path,
                       i.image_notes,
                       i.program_type as link_object_type,
                       i.rights_name,
                       i.source_name,
                       i.projectname as provider,
                       p.language_id,
                       p.image_type_id,
                       p.reason_id,
                       p.status,
                       p.createdby,
                       p.modifiedby,
                       p.image_notes,
                       p.currentstate,
                       p.datecreated,
                       p.datemodified,
                       p.previous_state
                FROM smartcrop_inputfiles i
                LEFT JOIN smartcrop_programimage p ON p.inputfileref = i.id
                WHERE p.inputfileref IS NULL
            """.strip()
            df_to_program = pg.execute_query(select_query)

            if df_to_program is not None and not df_to_program.empty:
                # Add fixed/default columns per .NET logic
                df_to_program = df_to_program.assign(
                    language_id=0,
                    image_type_id=0,
                    reason_id=0,
                    currentstate=0,
                    previous_state=0,
                    datecreated=datetime.utcnow(),
                    datemodified=datetime.utcnow(),
                )

                # Ensure integer types
                for col in [
                    "inputfileref",
                    "rights_id",
                    "source_id",
                    "link_object_id",
                    "language_id",
                    "image_type_id",
                    "reason_id",
                    "status",
                    "createdby",
                    "modifiedby",
                ]:
                    if col in df_to_program.columns:
                        df_to_program[col] = pd.to_numeric(df_to_program[col], errors="coerce").fillna(0).astype("int64")

                ok2, msg2 = pg.insert_records(
                    dataframe=df_to_program,
                    table_name=self.PROGRAMIMAGE_TABLE,
                    chunk_size=10000,
                    max_retries=3,
                )
                if not ok2:
                    return ok2, msg2
            else:
                logger.log_agnostic("INFO", "No programimage rows to derive")

            return True, {"message": "success"}

        except Exception as e:  # noqa: BLE001
            return False, {"message": str(e)}
