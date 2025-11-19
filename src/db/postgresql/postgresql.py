"""
This module provides a class for interacting with a PostgreSQL database.
It includes methods for inserting records, checking for existing records,
deleting records, and executing SQL queries.
"""

from sqlalchemy import create_engine, text, MetaData, Table, select, exists, bindparam, TextClause
import sqlalchemy.exc
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
from src.settings.config import app_secrets, app_settings
from src.core.log import logger
from src.utils.utils import traceback_to_dict
import json
import sys
from src.common.common import get_db_connection_parameters
import urllib
from dataclasses import dataclass
from io import StringIO
import csv
import pandas as pd
import asyncio
from datetime import datetime
import time


def get_password_from_instance_id(instance_id: str) -> str | None:
    """
    Get the password from the instance ID.

    Args:
        instance_id (str): The ID of the instance.

    Returns:
        str | None: The password if found, otherwise None.
    """
    for db in app_secrets['database_config']['databases']:
        if db.get('instance_id') == instance_id:
            return db.get('db_password')
    return None


@dataclass
class PostgreSQL:
    """
    Class for interacting with a PostgreSQL database.
    """

    def __init__(
        self,
        instance_connection_name: str,
        instance_id: str,
        db_name: str,
        db_port: int,
        db_user: str,
        db_password: str = None,
    ):
        """
        Initialize the PostgreSQL class.

        Args:
            instance_connection_name (str): The name of the instance connection.
            instance_id (str): The ID of the instance.
            db_name (str): The name of the database.
            db_port (int): The port of the database.
            db_user (str): The user of the database.
            db_password (str): The password of the database.
        """
        self.instance_connection_name = instance_connection_name
        self.instance_id = instance_id
        self.db_name = db_name
        self.db_port = db_port
        self.db_user = db_user
        database_password_encoded = urllib.parse.quote_plus(
            get_password_from_instance_id(self.instance_id)
        )
        self.db_password = database_password_encoded
        self.engine = create_engine(
            url=(
                f'postgresql+psycopg://{self.db_user}:{self.db_password}'
                f'@{self.instance_connection_name}/{self.db_name}'
            ),
            pool_size=20,  # Increased pool size
            max_overflow=10,  # Allow additional connections when pool is full
            pool_timeout=30,  # Timeout for getting connection from pool
            pool_recycle=1800,  # Recycle connections after 30 minutes
            pool_pre_ping=True,  # Verify connection is valid before using
            connect_args={
                "connect_timeout": 60,  # Connection timeout in seconds
                "keepalives": 1,  # Enable TCP keepalive
                "keepalives_idle": 30,  # Time between keepalive probes
                "keepalives_interval": 10,  # Time between probes if previous probe failed
                "keepalives_count": 5,  # Number of failed probes before connection is dead
            },
        )
        self.async_engine = create_async_engine(
            url=(
                f'postgresql+psycopg://{self.db_user}:{self.db_password}'
                f'@{self.instance_connection_name}/{self.db_name}'
            ),
            pool_size=20,  # Increased pool size
            max_overflow=10,  # Allow additional connections when pool is full
            pool_timeout=30,  # Timeout for getting connection from pool
            pool_recycle=1800,  # Recycle connections after 30 minutes
            pool_pre_ping=True,  # Verify connection is valid before using
            connect_args={
                "connect_timeout": 60,  # Connection timeout in seconds
                "keepalives": 1,  # Enable TCP keepalive
                "keepalives_idle": 30,  # Time between keepalive probes
                "keepalives_interval": 10,  # Time between probes if previous probe failed
                "keepalives_count": 5,  # Number of failed probes before connection is dead
            },
        )
        self.async_session = sessionmaker(
            bind=self.async_engine, class_=AsyncSession, expire_on_commit=False
        )
        self.metadata = MetaData()

        # Initialize retry variables
        max_retries = 3
        retry_delay = 1.0
        retries = 0
        connection_success = False

        # Try to establish connection with retries
        while retries <= max_retries and not connection_success:
            try:
                logger.log_agnostic(
                    level="INFO",
                    message=(
                        f"Establishing connection with `{self.instance_connection_name}` "
                        f"(attempt {retries+1}/{max_retries+1})..."
                    ),
                )
                self.engine.connect()
                connection_success = True
                logger.log_agnostic(
                    level="INFO",
                    message=(
                        f"Connection established with `{self.instance_connection_name}`."
                        f"(`{self.instance_id}`)."
                    ),
                )
            except Exception as e:  # noqa: BLE001
                retries += 1
                traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))

                if isinstance(e, sqlalchemy.exc.OperationalError):
                    if retries <= max_retries:
                        wait_time = retry_delay * (2 ** (retries - 1))
                        logger.log_agnostic(
                            level="WARNING",
                            message=(
                                f"Connection failed (attempt {retries}/{max_retries+1}): {str(e)}."
                                f" Retrying in {wait_time:.2f} seconds..."
                            ),
                        )
                        time.sleep(wait_time)
                    else:
                        logger.log_agnostic(
                            level="ERROR",
                            message=f"Connection failed after {max_retries+1} attempts: {str(e)}",
                        )
                        logger.log_agnostic(level="ERROR", message=traceback_json)
                else:
                    logger.log_agnostic(level="ERROR", message=f"Unexpected error: {str(e)}")
                    logger.log_agnostic(level="ERROR", message=traceback_json)
                    break  # Non-operational errors should not be retried

    def _handle_existing_records(
        self,
        connection,
        table_name: str,
        delete_column_name: str,
        delete_column_value: str,
    ) -> None:
        """Handle deletion of existing records within a transaction.

        Args:
            connection: SQLAlchemy connection object for database operations
            table_name: Name of the table to delete records from
            delete_column_name: Name of the column to use as deletion criteria
            delete_column_value: Value to match in the delete_column_name for deletion

        Returns:
            None
        """
        try:
            # Create or get table with reflection
            if not self.metadata.tables.get(table_name):
                table = Table(
                    table_name, self.metadata, extend_existing=True, autoload_with=self.engine
                )
            else:
                table = self.metadata.tables[table_name]

            # Validate column exists in reflected table
            if delete_column_name not in table.c:
                raise ValueError(
                    f"Column '{delete_column_name}' not found in table '{table_name}'"
                )

            exists_query = select(
                exists().where(table.c[delete_column_name] == bindparam('value'))
            )
            result = connection.execute(exists_query, {"value": delete_column_value}).scalar()

            if result:
                logger.log_agnostic(
                    "INFO",
                    (
                        f"Deleting existing records for {delete_column_name} "
                        f"`{delete_column_value}` in the table `{table_name}`..."
                    ),
                )

                delete_query = table.delete().where(
                    table.c[delete_column_name] == bindparam('value')
                )
                connection.execute(delete_query, {"value": delete_column_value})
                logger.log_agnostic("INFO", "Deletion completed successfully")
        except Exception as e:
            logger.log_agnostic("ERROR", f"Failed to handle existing records: {str(e)}")
            raise

    def _process_chunk(
        self,
        chunk_df: pd.DataFrame,
        chunk_num: int,
        total_chunks: int,
        total_rows: int,
        chunk_size: int,
        table_name: str,
        connection,
        max_retries: int,
    ) -> None:
        """Process a single chunk of data with retry logic.

        Args:
            chunk_df: Pandas DataFrame containing the chunk of data to process
            chunk_num: Current chunk number being processed
            total_chunks: Total number of chunks to process
            total_rows: Total number of rows across all chunks
            chunk_size: Number of rows in each chunk
            table_name: Name of the target table for insertion
            connection: SQLAlchemy connection object for database operations
            max_retries: Maximum number of retry attempts for failed operations

        Returns:
            None

        Note:
            Uses exponential backoff for retries to prevent overwhelming the database
            during error recovery.
        """
        retry_count = 0
        success = False

        while not success and retry_count < max_retries:
            try:
                chunk_df.to_sql(
                    name=table_name,
                    con=connection,
                    if_exists="append",
                    index=False,
                    method=self.psql_insert_copy,
                )
                success = True
                logger.log_agnostic(
                    "INFO",
                    (
                        f"Successfully processed chunk {chunk_num}/{total_chunks} "
                        f"({chunk_num * chunk_size}/{total_rows} records)"
                    ),
                )
            except Exception as e:  # noqa BLE001
                retry_count += 1
                error_str = str(e)

                if "SSL" in error_str or "EOF detected" in error_str:
                    recovery_delay = 5 + (2**retry_count)
                    logger.log_agnostic(
                        "WARNING",
                        (
                            f"SSL connection error detected. Waiting "
                            f"{recovery_delay} seconds for recovery..."
                        ),
                    )
                    time.sleep(recovery_delay)

                if retry_count < max_retries:
                    logger.log_agnostic(
                        "WARNING",
                        (
                            f"Failed to process chunk {chunk_num}, "
                            f"attempt {retry_count}/{max_retries}. "
                            f"Error: {error_str}. "
                            f"Retrying..."
                        ),
                    )
                    time.sleep(2**retry_count)
                else:
                    logger.log_agnostic(
                        "ERROR",
                        (
                            f"Failed to process chunk {chunk_num} after "
                            f"{max_retries} attempts. "
                            f"Rolling back all changes. "
                            f"Error: {error_str}"
                        ),
                    )
                    raise

        if not success:
            raise Exception(f"Failed to process chunk {chunk_num} after all retries")

    def insert_records(
        self,
        dataframe: pd.DataFrame,
        table_name: str,
        delete_if_exists: bool = False,
        delete_column_name: str = None,
        delete_column_value: str = None,
        chunk_size: int = 10000,
        max_retries: int = 3,
    ) -> tuple[bool, dict]:
        """
        Insert records into a specified table in the database
        using chunked processing and transaction management.
        All operations (deletion and insertions) are performed
        within a single transaction to ensure atomicity.
        Large datasets are automatically processed in chunks
        to manage memory usage and improve reliability.
        Failed chunks are retried with exponential backoff
        before failing the entire transaction.

        Args:
            dataframe (pd.DataFrame): The DataFrame containing the records to be inserted.
            table_name (str): The name of the table where records will be inserted.
            delete_if_exists (bool): If True, delete existing records with the same column
                value before inserting. Deletion is performed within the same transaction.
            delete_column_name (str): The name of the column to check for existing records.
            delete_column_value (str): The value of the column to check for existing records.
            chunk_size (int): Number of records to process in each chunk. Default is 10000.
                Larger chunks may improve performance but use more memory.
            max_retries (int): Maximum number of retry attempts for failed chunks. Default is 3.
                Each retry uses exponential backoff to prevent overwhelming the database.

        Returns:
            tuple[bool, dict]: A tuple containing:
                - bool: True if all chunks were successfully inserted, False if any chunk failed
                - dict: A dictionary with a "message" key containing either "success" or
                        error details if the operation failed

        Note:
            - All operations are performed in a single transaction.
            If any chunk fails after all retries,
            the entire transaction is rolled back to maintain data consistency.
            - Progress is logged for each chunk,
            including timing information and any retry attempts.
            - Memory usage is optimized by processing the dataframe
            in chunks rather than all at once.
        """
        try:
            total_rows = len(dataframe)
            chunks = [dataframe[i : i + chunk_size] for i in range(0, total_rows, chunk_size)]
            total_chunks = len(chunks)

            logger.log_agnostic(
                "INFO",
                (
                    f"Starting to write {total_rows} records to table `{table_name}` "
                    f"in {total_chunks} chunks of {chunk_size} records each..."
                ),
            )

            start_time = datetime.now()

            with self.engine.connect() as connection, connection.begin():
                try:
                    if delete_if_exists:
                        self._handle_existing_records(
                            connection,
                            table_name,
                            delete_column_name,
                            delete_column_value,
                        )

                    for chunk_num, chunk_df in enumerate(chunks, 1):
                        self._process_chunk(
                            chunk_df,
                            chunk_num,
                            total_chunks,
                            total_rows,
                            chunk_size,
                            table_name,
                            connection,
                            max_retries,
                        )

                    elapsed_time = datetime.now() - start_time
                    logger.log_agnostic(
                        "INFO",
                        (
                            f"Successfully inserted all {total_rows} records "
                            f"in {elapsed_time} seconds."
                        ),
                    )
                    return True, {"message": "success"}

                except Exception as e:  # noqa BLE001
                    error_msg = f"Failed to insert records: {str(e)}"
                    logger.log_agnostic("ERROR", error_msg)
                    return False, {"message": error_msg}

        except Exception:  # noqa BLE001
            traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
            logger.log_agnostic(level="ERROR", message=traceback_json)
            return False, traceback_to_dict(sys.exc_info())

    def check_entry_exists(
        self,
        table_name: str,
        column_name: str,
        value: str,
    ) -> bool:
        """
        Check if a record exists in the specified table based on the given column and value.

        Args:
            table_name (str): The name of the table to check.
            column_name (str): The name of the column to check.
            value (str): The value to check against the column.

        Returns:
            bool: True if the record exists, False otherwise.
        """
        metadata = MetaData()
        table = Table(table_name, metadata, autoload_with=self.engine)
        stmt = select(table).where(table.c[column_name] == value)
        with self.engine.connect() as connection:
            result = connection.execute(stmt)
            # Check if any result exists
            exists = result.fetchone() is not None
        return exists

    def delete_records(self, table_name: str, column_name: str, value: str) -> tuple[bool, dict]:
        """
        Delete records from a specified table based on the given column and value.
        Args:
            table_name (str): The name of the table to delete records from.
            column_name (str): The name of the column to use for the deletion.
            value (str): The value of the column to use for the deletion.

        Returns:
            tuple[bool, dict]: A tuple containing a boolean indicating the success status
            and a dictionary containing the message.
        """
        try:
            Session = sessionmaker(bind=self.engine)  # noqa: N806
            session = Session()
            metadata = MetaData()
            table = Table(table_name, metadata, autoload_with=self.engine)
            session.query(table).filter(table.c[column_name] == value).delete(
                synchronize_session=False
            )
            session.commit()
            logger.log_agnostic("INFO", f"Records with {column_name} = {value} have been deleted.")
            return True, {"message": "success"}
        except Exception:  # noqa: BLE001
            session.rollback()
            traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
            logger.log_agnostic(level="ERROR", message=traceback_json)
            return False, traceback_to_dict(sys.exc_info())
        finally:
            session.close()

    @staticmethod
    def psql_insert_copy(table, conn, keys, data_iter):
        """
        Execute SQL statement inserting data using PostgreSQL's COPY command.

        Args:
            table (pandas.io.sql.SQLTable): SQLAlchemy table object representing the target table
            conn (sqlalchemy.engine.Engine): SQLAlchemy connection object
            keys (list[str]): List of column names to insert data into
            data_iter (Iterable): Iterator containing the data to be inserted

        Note:
            This method is optimized for bulk inserts using PostgreSQL's COPY command,
            which is significantly faster than individual INSERT statements.
        """
        # gets a DBAPI connection that can provide a cursor
        dbapi_conn = conn.connection
        with dbapi_conn.cursor() as cur:
            s_buf = StringIO()
            writer = csv.writer(s_buf)
            writer.writerows(data_iter)
            s_buf.seek(0)

            columns = ', '.join('"{}"'.format(k) for k in keys)
            table_name = f"{table.schema}.{table.name}" if table.schema else table.name
            sql = 'COPY {} ({}) FROM STDIN WITH CSV'.format(table_name, columns)
            with cur.copy(sql) as copy:
                copy.write(s_buf.getvalue())

    def execute_query(self, query: str, params=None):
        """
        Execute a SQL query and return the result.

        Args:
            query (str): SQL query to execute.
            params (dict): Parameters for the query.

        Returns:
            Result of the query as a pandas DataFrame if it's a SELECT query, else None.
        """
        try:
            with self.engine.connect() as connection:
                result = connection.execute(text(query), params or {})
                # If the query is a SELECT statement, fetch the results
                if query.strip().lower().startswith("select"):
                    return pd.DataFrame(result.fetchall(), columns=result.keys())
                else:
                    # For non-SELECT queries, commit the transaction
                    connection.commit()
                    return None
        except Exception as e:
            traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
            logger.log_agnostic(level="ERROR", message=traceback_json)
            raise e

    async def execute_query_async(
        self, query: str, params=None, max_retries: int = 3, retry_delay: float = 1.0
    ):
        """
        Execute a SQL query asynchronously and return the result with retry capabilities.

        Args:
            query (str): SQL query to execute.
            params (dict): Parameters for the query.
            max_retries (int): Maximum number of retry attempts for transient errors.
            retry_delay (float): Initial delay between retries in seconds
                                 (will be exponentially increased).

        Returns:
            Result of the query as a pandas DataFrame if it's a SELECT query, else None.
        """
        retries = 0
        last_exception = None

        # Convert query to TextClause once outside the retry loop
        if not isinstance(query, TextClause):
            query = text(query)

        # Determine if this is a SELECT query for later use
        if isinstance(query, TextClause):
            is_select = query.text.strip().lower().startswith("select")
        else:
            is_select = query.strip().lower().startswith("select")

        while retries <= max_retries:
            try:
                logger.log_agnostic(
                    level="INFO",
                    message=f"Executing query (attempt {retries+1}/{max_retries+1}): {query}",
                )

                async with self.async_session() as session:
                    try:
                        result = await session.execute(query, params or {})

                        if is_select:
                            data = pd.DataFrame(result.fetchall(), columns=result.keys())
                            await session.commit()
                            return data
                        else:
                            await session.commit()
                            return None

                    except Exception as e:
                        await session.rollback()
                        raise e from e

            except (sqlalchemy.exc.OperationalError, sqlalchemy.exc.DBAPIError) as e:
                last_exception = e

                # Log the specific error
                traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
                logger.log_agnostic(
                    level="WARNING",
                    message=f"DB operation failed (attempt {retries+1}/{max_retries+1}): {str(e)}",
                )

                # For transient errors, retry if we haven't exceeded max retries
                if retries < max_retries:
                    # Exponential backoff
                    wait_time = retry_delay * (2**retries)
                    logger.log_agnostic(
                        level="INFO", message=f"Retrying in {wait_time:.2f} seconds..."
                    )
                    await asyncio.sleep(wait_time)
                    retries += 1
                    continue

                # If it's not a retriable error or we've exhausted retries
                logger.log_agnostic(
                    level="ERROR", message=f"Query failed after {retries+1} attempts: {str(e)}"
                )
                logger.log_agnostic(level="ERROR", message=f"Error details: {traceback_json}")
                raise last_exception from e

        # This should never be reached due to the raise in the loop, but just in case
        if last_exception:
            raise last_exception from None

    async def execute_many(self, query: str, params_list: list):
        """
        Execute a SQL query multiple times with different parameters.
        This is optimized for bulk operations like inserts or updates.

        Args:
            query (str): SQL query to execute.
            params_list (list): List of parameter dictionaries, one for each execution.

        Returns:
            None

        Raises:
            Exception: If any execution fails
        """
        async with self.async_session() as session:
            try:
                if not params_list:
                    logger.log_agnostic(
                        level="WARNING",
                        message="execute_many called with empty parameters list",
                    )
                    return

                logger.log_agnostic(
                    level="INFO",
                    message=f"Executing batch query with {len(params_list)} parameter sets",
                )

                await session.execute(text(query), params_list)
                await session.commit()

                logger.log_agnostic(
                    level="INFO",
                    message=f"Successfully executed batch query\
                       with {len(params_list)} parameter sets",
                )

            except Exception as e:
                await session.rollback()
                traceback_json = json.dumps(traceback_to_dict(sys.exc_info()))
                logger.log_agnostic(
                    level="ERROR", message=f"Failed to execute batch query: {str(e)}"
                )
                logger.log_agnostic(level="ERROR", message=traceback_json)
                raise e


# Given an instance ID, get connection parameters from app_config
instance_id = "1"
instance_details = get_db_connection_parameters(
    app_settings=app_settings, app_secrets=app_secrets, instance_id=instance_id
)
# Establish PostgreSQL connection with `xperi-dev` database
postgresql_obj__xperi_db = PostgreSQL(
    instance_connection_name=instance_details.get("instance_connection_name"),
    instance_id=instance_details.get("instance_id"),
    db_name=instance_details.get("db_name"),
    db_port=instance_details.get("db_port"),
    db_user=instance_details.get("db_user"),
)
