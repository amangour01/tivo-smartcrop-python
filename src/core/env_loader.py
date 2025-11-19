"""
This module is responsible for loading environment variables.
It is kept separate to avoid circular dependencies and ensure environment
variables are loaded before any other module initialization.
"""

import os
import yaml
import logging


def load_environment_variables():
    """
    Load environment variables from env.yml file.
    This function should be called at the very beginning of the application
    before any other imports or configurations.
    """
    try:
        with open("env.yml", "r") as f:
            env = yaml.safe_load(f)
            if not isinstance(env, dict):
                raise ValueError("env.yml must contain a dictionary of key-value pairs")

            for key, value in env.items():
                os.environ[key] = str(value)

            logging.info("Environment variables loaded successfully")

    except FileNotFoundError:
        logging.warning("env.yml not found, skipping environment variable loading")
    except (yaml.YAMLError, ValueError) as e:
        logging.error(f"Error loading environment variables: {str(e)}")
        raise
