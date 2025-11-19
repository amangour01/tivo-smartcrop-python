"""
Standalone testing environment for project modules.

This script provides a convenient way to test and verify any module or functionality
from the project without running the full FastAPI application. Simply import the
desired module and write test code here.

Example Usage:
    1. Import the module you want to test:
       `from src.your_module import your_function`

    2. Write your test code below the imports

    3. Run the script:
       ```
       $env:PYTHONPATH = "<path-to-project>/consolidated-microservices"
       & .venv/Scripts/python.exe src/tests/standalone_calls.py
       ```

Current Example:
    Testing DynamoDB operations by importing and using dynamodb_utils module
"""

from src.core.env_loader import load_environment_variables  # noqa E402

load_environment_variables()  # noqa E402
from src.db.postgresql.postgresql import postgresql_obj__xperi_db  # noqa E402
import pandas as pd  # noqa E402
import os  # noqa E402
import logging  # noqa E402

input_folder = r"C:\Users\e430316\Downloads\parquet_files-20250321T050729Z-001\parquet_files"
combined_df = pd.DataFrame()
for x in os.listdir(input_folder):
    logging.info(f"Reading parquet file {x}...")
    parquet_file = os.path.join(input_folder, x)
    dataframe = pd.read_parquet(parquet_file)
    combined_df = pd.concat([combined_df, dataframe], ignore_index=True)

logging.info("Removing duplicate records based on cosmoID...")
combined_df = combined_df.drop_duplicates(subset=["cosmoID"], keep="first")

logging.info("Inserting records...")
postgresql_obj__xperi_db.insert_records(dataframe=combined_df, table_name="program_metadata")
