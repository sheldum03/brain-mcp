import logging
from typing import Dict, List, Optional, Any, Union, Sequence
from app import mcp
from brain_mcp.client import brain_client
from config import load_config
from error_handler import handle_tool_error

logger = logging.getLogger(__name__)

@mcp.tool()
def get_glossary_terms(email: str = "", password: str = "") -> List[Dict[str, str]]:
    """
    Get glossary terms from WorldQuant BRAIN forum.

    Note: This uses Playwright and is implemented in forum_functions.py

    Args:
        email: Your BRAIN platform email address (optional if in config)
        password: Your BRAIN platform password (optional if in config)

    Returns:
        A list of glossary terms with definitions
    """
    try:
        config = load_config()
        credentials = config.get("credentials", {})
        email = email or credentials.get("email")
        # Password is never loaded from config for security — must be provided explicitly.
        password = password
        if not email or not password:
            if brain_client.is_authenticated():
                cookies = brain_client.session.cookies
                return brain_client.get_glossary_terms(cookies=cookies)
            raise ValueError("Authentication credentials not provided. Please authenticate first or provide password explicitly.")
    except Exception as e:
        logger.error(f"Error in get_glossary_terms tool: {e}")
        return [handle_tool_error(e, context="get_glossary_terms")]

@mcp.tool()
def search_forum_posts(search_query: str, email: str = "", password: str = "",
                       max_results: int = 50) -> Dict[str, Any]:
    """
    Search forum posts on WorldQuant BRAIN support site.

    Note: This uses Playwright and is implemented in forum_functions.py

    Args:
        search_query: Search term or phrase
        email: Your BRAIN platform email address (optional if in config)
        password: Your BRAIN platform password (optional if in config)
        max_results: Maximum number of results to return (default: 50)

    Returns:
        Search results with analysis
    """
    try:
        config = load_config()
        credentials = config.get("credentials", {})
        email = email or credentials.get("email")
        # Password is never loaded from config for security.
        password = password
        if not email or not password:
            if brain_client.is_authenticated():
                cookies = brain_client.session.cookies
                return brain_client.search_forum_posts(cookies=cookies, search_query=search_query, max_results=max_results)
            return {"error": "Authentication credentials not provided. Please authenticate first or provide password explicitly."}

        if brain_client.is_authenticated():
            cookies = brain_client.session.cookies
            return brain_client.search_forum_posts(cookies=cookies, search_query=search_query, max_results=max_results)
        else:
            return brain_client.search_forum_posts(email=email, password=password, search_query=search_query, max_results=max_results)
    except Exception as e:
        return handle_tool_error(e, context="search_forum_posts")

@mcp.tool()
def read_forum_post(article_id: str, email: str = "", password: str = "",
                    include_comments: bool = True) -> Dict[str, Any]:
    """
    Get a specific forum post by article ID.

    Note: This uses Playwright and is implemented in forum_functions.py

    Args:
        article_id: The article ID to retrieve (e.g., "32984819083415-新人求模板")
        email: Your BRAIN platform email address (optional if in config)
        password: Your BRAIN platform password (optional if in config)

    Returns:
        Forum post content with comments
    """
    try:
        config = load_config()
        credentials = config.get("credentials", {})
        email = email or credentials.get("email")
        # Password is never loaded from config for security.
        password = password
        if not email or not password:
            if brain_client.is_authenticated():
                cookies = brain_client.session.cookies
                return brain_client.read_forum_post(cookies=cookies, article_id=article_id, include_comments=include_comments)
            return {"error": "Authentication credentials not provided. Please authenticate first or provide password explicitly."}

        if brain_client.is_authenticated():
            cookies = brain_client.session.cookies
            return brain_client.read_forum_post(cookies=cookies, article_id=article_id, include_comments=include_comments)
        else:
            return brain_client.read_forum_post(email=email, password=password, article_id=article_id, include_comments=include_comments)
    except Exception as e:
        return handle_tool_error(e, context="read_forum_post")
