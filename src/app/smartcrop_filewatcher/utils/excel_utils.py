"""Excel parsing utilities for provider files.

This module provides helpers similar to the .NET ExcelUtility but using
`pandas` and `openpyxl` to robustly load xlsx files and extract columns
with sane defaults.
"""

from __future__ import annotations

from typing import Any, Iterable, List
import pandas as pd


def read_excel_as_dataframe(file_path: str) -> pd.DataFrame:
    """Load an Excel file into a DataFrame.

    Args:
        file_path: Absolute path to an .xlsx/.xls file

    Returns:
        DataFrame with string column names and values as objects/strings
    """
    df = pd.read_excel(file_path, engine="openpyxl")
    # Normalize headers to strings and strip whitespace
    df.columns = [str(c).strip() for c in df.columns]
    return df


def get_column_value(row: pd.Series, column: str) -> Any:
    """Return a cell value by column name, compatible with missing columns.

    Args:
        row: Pandas Series representing a row
        column: Column name to extract

    Returns:
        The value if present; otherwise None
    """
    if column in row.index:
        val = row[column]
        if pd.isna(val):
            return None
        return val
    return None


