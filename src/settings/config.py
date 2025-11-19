"""
This file contains the settings for the application.
"""

import os
import yaml
from src.core.log import logger


class Settings:
    """
    This class contains the settings for the application.
    """

    def __init__(self):
        """
        This class contains the settings for the application.
        """
        self.app_secrets = self.load_secrets()
        self.app_config = self.load_config()
        # self.app_prompts = self.load_prompts()
        self.aws_service_account = self._get_aws_service_account()

    def load_secrets(self):
        """Load application secrets from the .secrets.yml file.

        Returns:
            dict: Dictionary containing application secrets loaded from YAML file.
        """
        with open("secrets/.secrets.yml", "r", encoding="utf-8") as f:
            return yaml.safe_load(f)

    def load_config(self):
        """Load application configuration from the config.yml file.

        Returns:
            dict: Dictionary containing application configuration loaded from YAML file.
        """
        with open("src/settings/config.yml", "r", encoding="utf-8") as f:
            return yaml.safe_load(f)

    # def load_prompts(self):
    #     """Load application prompts from the prompts.yml file.

    #     Returns:
    #         dict: Dictionary containing application prompts loaded from YAML file.
    #     """
    #     with open("src/prompts/prompts.yml", "r", encoding="utf-8") as f:
    #         return yaml.safe_load(f)

    def _get_aws_service_account(self):
        """Get the AWS service account configuration based on environment variables.

        Returns:
            dict: Service account configuration for the current AWS account and environment.
        """
        environment = os.getenv("DEPLOYMENT_CONFIG__ENVIRONMENT", "dev")
        if environment == "local":
            environment = "dev"
        account_id = os.getenv("DEPLOYMENT_CONFIG__AWS_ACCOUNT_ID")

        # Find the service account configuration matching the AWS account ID
        service_account = next(
            (
                acc
                for acc in self.app_config['aws_config']['service_accounts']
                if acc['account_id'] == account_id
            ),
            self.app_config['aws_config']['service_accounts'][
                0
            ],  # Default to first account if not found
        )

        # Return the environment-specific configuration
        return service_account[environment]


settings = Settings()
app_settings = settings.app_config
app_secrets = settings.app_secrets
# app_prompts = settings.app_prompts
aws_service_account = settings.aws_service_account
logger.log_agnostic(
    level="INFO",
    message="Settings loaded successfully.",
    extra_fields={"app_settings": app_settings},
)
