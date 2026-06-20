"""Configuration management for the brain-mcp server."""

import json
import logging
import os
from pathlib import Path

logger = logging.getLogger(__name__)

def _resolve_config_path(for_write: bool = False) -> str:
    """
    Resolve the configuration file path.

    Checks for a file specified by the MCP_CONFIG_FILE environment variable,
    then falls back to user_config.json in the same directory as this module.
    """
    if 'MCP_CONFIG_FILE' in os.environ:
        return os.environ['MCP_CONFIG_FILE']

    config_path = Path(__file__).parent.parent / "user_config.json"

    if for_write:
        try:
            config_path.parent.mkdir(parents=True, exist_ok=True)
        except (IOError, OSError) as e:
            logger.warning(f"Could not create config directory {config_path.parent}: {e}")
            import tempfile
            return tempfile.NamedTemporaryFile(delete=False).name

    return str(config_path)

def load_config() -> dict:
    """Load configuration from file."""
    config_file = _resolve_config_path()
    if os.path.exists(config_file):
        try:
            with open(config_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except (IOError, json.JSONDecodeError) as e:
            logger.error(f"Error loading config file {config_file}: {e}")
    return {}

def save_config(config: dict):
    """Save configuration to file using the resolved config path."""
    config_file = _resolve_config_path(for_write=True)
    try:
        with open(config_file, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=2)
    except IOError as e:
        logger.error(f"Error saving config file to {config_file}: {e}")
