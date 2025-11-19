"""
AWS-specific configuration utilities.

This module intentionally reads the config.yml file directly instead of using app_settings
from config.py to avoid circular dependencies in the logging system. The dependency chain is:

1. config.py imports logger from log.py for logging configuration events
2. log.py needs S3 bucket configuration for log rotation
3. If log.py imported app_settings from config.py, it would create a circular import:
   - config.py -> log.py -> config.py

By reading config.yml directly in this module:
- We break the circular dependency
- log.py can safely import this module
- config.py can safely import logger
"""

import yaml
import os
from pathlib import Path
import logging


def get_s3_logs_bucket():
    """
    Get the S3 bucket URI for log storage.

    This function reads config.yml directly instead of using app_settings to avoid
    circular dependencies between logging and configuration modules.

    Returns:
        str: The S3 bucket URI for logs, or None if not configured

    Note:
        This intentionally duplicates config reading logic to break circular dependencies
        in the logging system. See module docstring for detailed explanation.
    """
    # Get the config file path relative to this module
    config_path = os.path.join(Path(__file__).parent, 'config.yml')

    try:
        with open(config_path, 'r') as f:
            config = yaml.safe_load(f)

        # Get deployment environment from environment variables
        env = os.getenv('DEPLOYMENT_CONFIG__ENVIRONMENT', 'dev')
        aws_account_id = os.getenv('DEPLOYMENT_CONFIG__AWS_ACCOUNT_ID')

        if not aws_account_id:
            raise ValueError("AWS account ID not found in environment variables")

        if aws_account_id != "565393058774":
            raise ValueError(
                f"AWS account ID {aws_account_id} is not supported. "
                "Only account 565393058774 is configured."
            )

        service_accounts = config.get('aws_config', {}).get('service_accounts', [])
        for account in service_accounts:
            if account.get('account_id') == str(aws_account_id):
                return account.get(env, {}).get('s3_bucket__logs')
        return None

    except Exception as e:  # noqa BLE001
        logging.warning(f"Warning: Failed to read S3 logs bucket configuration: {str(e)}")
        return None
