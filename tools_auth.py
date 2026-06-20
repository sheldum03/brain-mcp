from typing import Dict, List, Optional, Any, Union, Sequence
from app import mcp
from brain_mcp.client import brain_client
from config import load_config, save_config
from error_handler import handle_tool_error

@mcp.tool()
def authenticate(email: Optional[str] = "", password: Optional[str] = "") -> Dict[str, Any]:
    """
    🔐 Authenticate with WorldQuant BRAIN platform.

    This is the first step in any BRAIN workflow. You must authenticate before using any other tools.

    Args:
        email: Your BRAIN platform email address (optional if in config or .brain_credentials)
        password: Your BRAIN platform password (optional if in config or .brain_credentials)

    Returns:
        Authentication result with user info and permissions
    """
    try:
        # Load config to get credentials if not provided
        config = load_config()
        credentials = config.get("credentials", {})
        email = email or credentials.get("email")
        # Password is NEVER loaded from config for security reasons — it must be
        # provided explicitly on each authenticate call or via in-memory cache.
        password = password  # do NOT fall back to config["credentials"]["password"]
        if not email:
            return {"error": "Email address not provided and not found in config."}
        if not password:
            return {"error": "Password not provided. For security, passwords are not stored in config. Please provide your password explicitly."}

        auth_result = brain_client.authenticate(email, password)

        # Save successful credentials — only email, NEVER the password.
        # The password is kept in-memory only via brain_client.auth_credentials
        # to avoid persisting plaintext credentials to disk.
        if auth_result.get('status') == 'authenticated':
            if 'credentials' not in config:
                config['credentials'] = {}
            config['credentials']['email'] = email
            # Intentionally NOT saving password to config — see comment above.
            save_config(config)

        return auth_result
    except Exception as e:
        return handle_tool_error(e, context="authenticate")

@mcp.tool()
def manage_config(action: str = "get", settings: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    🔧 Manage configuration settings - get or update configuration.

    Args:
        action: Action to perform ("get" to retrieve config, "set" to update config)
        settings: Configuration settings to update (required when action="set")

    Returns:
        Current or updated configuration including authentication status
    """
    if action == "get":
        config = load_config()
        auth_status = brain_client.get_authentication_status()

        return {
            "config": config,
            "auth_status": auth_status,
            "is_authenticated": brain_client.is_authenticated()
        }

    elif action == "set":
        if settings is None:
            return {"error": "Settings parameter is required when action='set'"}

        config = load_config()
        config.update(settings)
        save_config(config)
        return config

    else:
        return {"error": f"Invalid action '{action}'. Use 'get' or 'set'."}
