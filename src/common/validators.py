"""
Common validation utilities for the application.

This module contains validation functions that are used across different endpoints
and services. Each validation function follows a consistent pattern of returning
a tuple containing:
    - A boolean indicating validity
    - An optional error response (None if valid)
"""

from typing import Dict, Any, Tuple, Optional
from src.common.responses import CustomJSONResponse
from src.utils.utils import read_master_source_list, get_file_type
import json
from src.settings.config import app_settings
import os


def validate_transformation_availablity(
    source_id: str,
) -> Tuple[bool, Optional[CustomJSONResponse]]:
    """
    Validate source ID against transformation available source list.

    Args:
        source_id: The source ID to validate

    Returns:
        Tuple[bool, Optional[CustomJSONResponse]]:
            - First element: True if valid, False if invalid
            - Second element: None if valid, CustomJSONResponse with error if invalid
    """
    source_list_path = app_settings['data_transformation']['transformation_availablity']
    with open(source_list_path, 'r') as f:
        transformation_data = json.load(f)

    if source_id not in transformation_data['source_ids']:
        return False, CustomJSONResponse(
            status_code=400,
            content={
                "error": "Transformation not available",
                "details": {
                    "source_id": source_id,
                    "error": "Source ID not found in transformation availablity source list",
                },
            },
        )
    return True, None


def validate_file_format(
    source_id: str, file_type: str
) -> Tuple[bool, Optional[CustomJSONResponse]]:
    """
    Validate file format based on source ID.

    Args:
        source_id: The source ID to validate
        file_type: The file type to validate (e.g., '.pdf', '.xlsx', '.csv', '.xml')

    Returns:
        Tuple[bool, Optional[CustomJSONResponse]]:
            - First element: True if valid, False if invalid
            - Second element: None if valid, CustomJSONResponse with error if invalid
    """
    file_format_mapping = app_settings['data_transformation']['transformation_file_format']
    with open(file_format_mapping, 'r') as f:
        transformation_mapping_data = json.load(f)

    # Get the file format for the source ID
    file_format = None

    # Check if source_id exists in the mapping
    # First check if it's in the nested 'source_ids' structure for XML formats
    if (
        'source_ids' in transformation_mapping_data
        and source_id in transformation_mapping_data['source_ids']
    ):
        # Handle XML special case where it's a nested structure
        if 'xml' in transformation_mapping_data['source_ids'][source_id]:
            file_format = 'xml'
        else:
            file_format = transformation_mapping_data['source_ids'][source_id]

    if not file_format:
        return False, {
            "status_code": 400,
            "content": {
                "error": "Invalid source ID or file format mapping",
                "details": {
                    "source_id": source_id,
                    "error": "Source ID not found in transformation mapping or has invalid format",
                },
            },
        }

    # Normalize file_type to lowercase and remove any leading dot
    file_type = file_type[1:].lower() if file_type.startswith('.') else file_type.lower()

    # Define valid file extensions for each file format
    valid_extensions = {
        'excel_column': ['xlsx', 'xls', 'xlsm', 'xlsb'],
        'excel_matrix': ['xlsx', 'xls', 'xlsm', 'xlsb'],
        'pdf_column': ['pdf'],
        'pdf_matrix': ['pdf'],
        'pdf_paragraph': ['pdf'],
        'csv_column': [
            'csv',
            'xlsx',
            'xls',
        ],
        'xml': ['xml'],
        'word_column': ['doc', 'docx'],
        'word_matrix': ['doc', 'docx'],
        'word_paragraph': ['doc', 'docx'],
        'excel_paragraph': ['xlsx', 'xls', 'xlsm', 'xlsb'],
        'txt': ['txt'],
        'website': ['website'],
        'email': ['email'],
        'html': ['html'],
    }

    # Check if the file format is supported
    if file_format not in valid_extensions:
        return False, {
            "status_code": 400,
            "content": {
                "error": "Unsupported file format",
                "details": {
                    "source_id": source_id,
                    "file_format": file_format,
                    "error": "The file format for this source ID is not supported",
                },
            },
        }

    # Check if the file type is valid for the file format
    if file_type not in valid_extensions[file_format]:
        return False, {
            "status_code": 400,
            "content": {
                "error": "Invalid file type for source ID",
                "details": {
                    "source_id": source_id,
                    "file_format": file_format,
                    "expected_file_types": valid_extensions[file_format],
                    "received_file_type": file_type,
                    "error": f"Expected file types: {', '.join(valid_extensions[file_format])}",
                },
            },
        }

    return True, None


def validate_source_id(source_id: str) -> Tuple[bool, Optional[CustomJSONResponse]]:
    """
    Validate source ID against master source list.

    Args:
        source_id: The source ID to validate

    Returns:
        Tuple[bool, Optional[CustomJSONResponse]]:
            - First element: True if valid, False if invalid
            - Second element: None if valid, CustomJSONResponse with error if invalid
    """
    master_sources = read_master_source_list()
    if int(source_id) not in master_sources['source_id'].values:
        return False, CustomJSONResponse(
            status_code=400,
            content={
                "error": "Invalid source ID in the request",
                "details": {
                    "source_id": source_id,
                    "error": "Source ID not found in master source list",
                },
            },
        )
    return True, None


def validate_buzzcollect_source(source_id: str) -> bool:
    """
    Validate source ID against Buzzcollect source list.

    Args:
        source_id: The source ID to validate

    Returns:
        bool:
            - True if valid, False if invalid
    """
    # Read Buzzcollect sources
    mapping_file_path = app_settings['data_transformation']['buzzcollect_source_list']
    with open(mapping_file_path, 'r') as f:
        buzzcollect_source_list = json.load(f)

    return source_id in buzzcollect_source_list['source_ids']


def validate_source_name(source_name: str) -> Tuple[bool, Optional[CustomJSONResponse]]:
    """
    Validate source name against master source list.

    Args:
        source_name: The source name to validate

    Returns:
        Tuple[bool, Optional[CustomJSONResponse]]:
            - First element: True if valid, False if invalid
            - Second element: None if valid, CustomJSONResponse with error if invalid
    """
    master_sources = read_master_source_list()
    if source_name not in master_sources['source_name'].values:
        return False, CustomJSONResponse(
            status_code=400,
            content={
                "error": "Invalid source name in the request",
                "details": {
                    "source_name": source_name,
                    "error": "Source name not found in master source list",
                },
            },
        )
    return True, None


def validate_file_type(
    file_path: str, file_format: str
) -> Tuple[bool, Optional[CustomJSONResponse]]:
    """
    Validate file type based on file format.

    Args:
        file_path: Path to the file to validate
        file_format: The expected file format

    Returns:
        Tuple[bool, Optional[CustomJSONResponse]]:
            - First element: True if valid, False if invalid
            - Second element: None if valid, CustomJSONResponse with error if invalid
    """
    file_type = get_file_type(file_path)
    if (file_format in ['pdf_column', 'pdf_matrix'] and file_type != 'application/pdf') or (
        file_format in ['excel_column', 'excel_matrix']
        and file_type != 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        and file_type != 'application/vnd.ms-excel'
    ):
        error_msg = (
            "Expected PDF file type"
            if file_format in ['pdf_column', 'pdf_matrix']
            else "Expected XLSX or XLS file type"
        )
        return False, CustomJSONResponse(
            status_code=400,
            content={
                "error": "Invalid file type in the request",
                "details": {
                    "file_type": file_type,
                    "error": error_msg,
                },
            },
        )
    return True, None


def validate_required_fields(
    data: Dict[str, Any], required_fields: list[str]
) -> Tuple[bool, Optional[CustomJSONResponse]]:
    """
    Validate that all required fields are present in the data.

    Args:
        data: Dictionary containing the data to validate
        required_fields: List of field names that must be present and non-None

    Returns:
        Tuple[bool, Optional[CustomJSONResponse]]:
            - First element: True if all required fields are present, False otherwise
            - Second element: None if valid, CustomJSONResponse with error if invalid
    """
    missing_fields = [
        field for field in required_fields if field not in data or data[field] is None
    ]

    if missing_fields:
        return False, CustomJSONResponse(
            status_code=400,
            content={
                "error": "Missing required fields",
                "details": {
                    "missing_fields": missing_fields,
                },
            },
        )
    return True, None


def validate_file_keywords(file_path: str, source_id: str, file_type: str) -> str:
    """
    Validate that the file contains required keywords for the given source_id.

    This function checks if the file content contains any of the keywords defined
    in the source_validation.json configuration file for the given source_id.

    Args:
        file_path: Path to the file to validate
        source_id: The source ID to check keywords for
        file_type: The file extension (e.g., 'pdf', 'xlsx', 'xml', 'doc', 'txt')

    Returns:
        str:
            - "true" if keywords are found in the file
            - "false" if keywords are not found
            - "N/A" if source_id is not in the validation config
    """
    from src.core.log import logger

    # Load validation configuration
    validation_config_path = os.path.join(
        os.path.dirname(os.path.dirname(__file__)),
        'app',
        'data_transformation',
        'settings',
        'source_validation.json',
    )

    try:
        with open(validation_config_path, 'r', encoding='utf-8') as f:
            validation_data = json.load(f)
    except Exception as e:  # noqa: BLE001
        logger.log_agnostic(level="ERROR", message=f"Failed to load validation config: {str(e)}")
        return "N/A"

    # Check if source_id exists in validation config
    if source_id not in validation_data.get('source_ids', {}):
        return "N/A"

    keywords = validation_data['source_ids'][source_id]

    if not keywords or not isinstance(keywords, list):
        return "N/A"

    # Extract text content based on file type
    try:
        file_content = _extract_file_content(file_path, file_type)

        if not file_content:
            logger.log_agnostic(
                level="WARNING",
                message=f"No content extracted from file: {file_path} (type: {file_type})",
            )
            return "false"

        content_length = len(file_content)
        logger.log_agnostic(
            level="INFO",
            message=f"Extracted {content_length} characters from "
            f"{file_type} file for source_id {source_id}",
        )

        # Always use case-insensitive matching
        file_content = file_content.lower()
        keywords = [kw.lower() for kw in keywords]

        # Check if any keyword exists in the file content
        for keyword in keywords:
            if keyword in file_content:
                logger.log_agnostic(
                    level="INFO",
                    message=f"Keyword '{keyword}' found in file for source_id {source_id}",
                )
                return "true"

        logger.log_agnostic(
            level="INFO",
            message=f"None of the keywords {keywords} found in file for source_id {source_id}",
        )
        return "false"

    except Exception as e:  # noqa: BLE001
        # If extraction fails, return N/A
        logger.log_agnostic(level="ERROR", message=f"Error extracting content from file: {str(e)}")
        return "N/A"


def _extract_text_file_content(file_path: str) -> str:
    """Extract content from text-based files (txt, xml, html).

    Args:
        file_path: Path to the text-based file.

    Returns:
        str: Entire textual content extracted from the file.
    """
    with open(file_path, 'r', encoding='utf-8', errors='ignore') as f:
        return f.read()


def _extract_excel_content(file_path: str) -> str:
    """Extract content from Excel files using pandas or openpyxl.

    Args:
        file_path: Path to the Excel file.

    Returns:
        str: Concatenated textual content from all sheets in the workbook.
    """
    try:
        import pandas as pd

        excel_file = pd.ExcelFile(file_path)
        content_parts = []
        for sheet_name in excel_file.sheet_names:
            df = pd.read_excel(file_path, sheet_name=sheet_name)
            content_parts.append(df.to_string())
        return ' '.join(content_parts)
    except ImportError:
        # Fallback: try openpyxl for xlsx
        try:
            from openpyxl import load_workbook

            wb = load_workbook(file_path, read_only=True, data_only=True)
            content_parts = []
            for sheet in wb.worksheets:
                for row in sheet.iter_rows(values_only=True):
                    content_parts.extend([str(cell) for cell in row if cell is not None])
            return ' '.join(content_parts)
        except ImportError:
            return ""


def _extract_pdf_with_pdfplumber(file_path: str) -> str:
    """Extract PDF content using pdfplumber.

    Args:
        file_path: Path to the PDF file.

    Returns:
        str: Extracted text if available, otherwise an empty string.
    """
    try:
        import pdfplumber

        content_parts = []
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                text = page.extract_text()
                if text:
                    content_parts.append(text)
        extracted_text = ' '.join(content_parts)
        return extracted_text if extracted_text.strip() else ""
    except Exception:  # noqa: BLE001
        return ""


def _extract_pdf_with_pypdf2(file_path: str) -> str:
    """Extract PDF content using PyPDF2.

    Args:
        file_path: Path to the PDF file.

    Returns:
        str: Extracted text if available, otherwise an empty string.
    """
    try:
        import PyPDF2

        content_parts = []
        with open(file_path, 'rb') as f:
            pdf_reader = PyPDF2.PdfReader(f)
            for page in pdf_reader.pages:
                text = page.extract_text()
                if text:
                    content_parts.append(text)
        extracted_text = ' '.join(content_parts)
        return extracted_text if extracted_text.strip() else ""
    except Exception:  # noqa: BLE001
        return ""


def _extract_pdf_with_pymupdf(file_path: str) -> str:
    """Extract PDF content using PyMuPDF (fitz).

    Args:
        file_path: Path to the PDF file.

    Returns:
        str: Extracted text if available, otherwise an empty string.
    """
    try:
        import fitz  # PyMuPDF

        content_parts = []
        with fitz.open(file_path) as pdf:
            for page in pdf:
                content_parts.append(page.get_text())
        return ' '.join(content_parts)
    except Exception:  # noqa: BLE001
        return ""


def _extract_pdf_content(file_path: str) -> str:
    """Extract content from PDF files using multiple fallback methods.

    Args:
        file_path: Path to the PDF file.

    Returns:
        str: Extracted text using the first successful extraction method.
    """
    # Try pdfplumber first (best text extraction)
    content = _extract_pdf_with_pdfplumber(file_path)
    if content:
        return content

    # Fallback to PyPDF2
    content = _extract_pdf_with_pypdf2(file_path)
    if content:
        return content

    # Final fallback: PyMuPDF
    return _extract_pdf_with_pymupdf(file_path)


def _extract_word_content(file_path: str) -> str:
    """Extract content from Word documents.

    Args:
        file_path: Path to the Word document.

    Returns:
        str: Text aggregated from paragraphs and tables within the document.
    """
    try:
        from docx import Document

        doc = Document(file_path)
        content_parts = [paragraph.text for paragraph in doc.paragraphs]
        # Also extract text from tables
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    content_parts.append(cell.text)
        return ' '.join(content_parts)
    except ImportError:
        return ""


def _extract_file_content(file_path: str, file_type: str) -> str:
    """
    Extract text content from various file types efficiently.

    Args:
        file_path: Path to the file
        file_type: File extension (e.g., 'pdf', 'xlsx', 'xml', 'doc', 'txt')

    Returns:
        str: Extracted text content
    """
    file_type = file_type.lower().replace('.', '')

    if file_type in ['txt', 'xml', 'html']:
        return _extract_text_file_content(file_path)

    if file_type in ['xlsx', 'xls', 'xlsm', 'xlsb']:
        return _extract_excel_content(file_path)

    if file_type == 'pdf':
        return _extract_pdf_content(file_path)

    if file_type in ['doc', 'docx']:
        return _extract_word_content(file_path)

    return ""
