"""
Main module for running the FastAPI application.
"""

import os
import yaml
import socket
from pathlib import Path
from src.core.env_loader import load_environment_variables
import uvicorn
import logging


def get_local_ip():
    """Get the system's IP address using a UDP socket connection.

    Returns:
        str: The system's IP address. Falls back to '127.0.0.1' if unable to determine IP.
    """
    try:
        # Create a socket to get the system's IP
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        # Doesn't actually connect, just used to get local IP
        s.connect(('8.8.8.8', 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:  # noqa BLE001
        return "127.0.0.1"  # Fallback to localhost if unable to get IP


def load_config():
    """Load configuration from config.yml based on environment.

    Returns:
        tuple: A tuple containing:
            - dict: The loaded configuration dictionary
            - str: Host address to bind the server to
            - bool: Whether to enable auto-reload
    """
    config_path = Path(__file__).parent / "src" / "settings" / "config.yml"
    with open(config_path, "r") as f:
        config = yaml.safe_load(f)

    deployment_server = os.getenv("DEPLOYMENT_CONFIG__SERVER", "dev")

    # Get host configuration based on deployment server
    if deployment_server == "aws":
        # Allow external connections in AWS
        host = "0.0.0.0"  # noqa S104
        # Disable reload in production
        reload = False
    elif deployment_server == "dev":
        # Use system IP for local development
        host = get_local_ip()
        # Enable reload in development
        reload = True
    else:
        # Default to system IP if deployment_server is unknown
        host = get_local_ip()
        reload = True
        logging.warning(
            f"Warning: Unknown deployment server type '{deployment_server}';"
            "defaulting to local settings"
        )

    return config, host, reload


os.environ["PYTHONPATH"] = os.path.dirname(os.path.abspath(__file__))
load_environment_variables()

# Load configuration
config, host, reload = load_config()

# Configure logging
# Create a custom logging configuration
log_config = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {
            "()": "uvicorn.logging.DefaultFormatter",
            "fmt": "%(levelprefix)s %(message)s",
            "use_colors": None,
        },
        "access": {
            "()": "uvicorn.logging.AccessFormatter",
            "fmt": '%(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s',
        },
    },
    "handlers": {
        "default": {
            "formatter": "default",
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stderr",
        },
        "access": {
            "formatter": "access",
            "class": "logging.StreamHandler",
            "stream": "ext://sys.stdout",
        },
    },
    "loggers": {
        "uvicorn": {"handlers": ["default"], "level": "INFO", "propagate": False},
        "uvicorn.error": {"level": "INFO"},
        "uvicorn.access": {"handlers": [], "level": "INFO", "propagate": False},
    },
}

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8080"))
    logging.info(f"Starting server on {host}:{port}")
    uvicorn.run("main:app", host=host, port=port, reload=reload, log_config=log_config)
