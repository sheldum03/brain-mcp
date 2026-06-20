from typing import Dict, List, Optional, Any, Union, Sequence
from app import mcp
from brain_mcp.client import brain_client
from config import load_config, save_config
from error_handler import handle_tool_error

@mcp.tool()
def get_user_alphas(
    stage: str = "IS",
    limit: int = 30,
    offset: int = 0,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    submission_start_date: Optional[str] = None,
    submission_end_date: Optional[str] = None,
    order: Optional[str] = None,
    hidden: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    👤 Get user's alphas with advanced filtering, pagination, and sorting.

    This tool retrieves a list of your alphas, allowing for detailed filtering based on stage,
    creation date, submission date, and visibility. It also supports pagination and custom sorting.

    Args:
        stage (str): The stage of the alphas to retrieve.
            - "IS": In-Sample (alphas that have not been submitted).
            - "OS": Out-of-Sample (alphas that have been submitted).
            Defaults to "IS".
        limit (int): The maximum number of alphas to return in a single request.
            For example, `limit=50` will return at most 50 alphas. Defaults to 30.
        offset (int): The number of alphas to skip from the beginning of the list.
            Used for pagination. For example, `limit=50, offset=50` will retrieve alphas 51-100.
            Defaults to 0.
        start_date (Optional[str]): The earliest creation date for the alphas to be included.
            Filters for alphas created on or after this date.
            Example format: "2023-01-01T00:00:00Z".
        end_date (Optional[str]): The latest creation date for the alphas to be included.
            Filters for alphas created before this date.
            Example format: "2023-12-31T23:59:59Z".
        submission_start_date (Optional[str]): The earliest submission date for the alphas.
            Only applies to "OS" alphas. Filters for alphas submitted on or after this date.
            Example format: "2024-01-01T00:00:00Z".
        submission_end_date (Optional[str]): The latest submission date for the alphas.
            Only applies to "OS" alphas. Filters for alphas submitted before this date.
            Example format: "2024-06-30T23:59:59Z".
        order (Optional[str]): The sorting order for the returned alphas.
            Prefix with a hyphen (-) for descending order.
            Examples: "name" (sort by name ascending), "-dateSubmitted" (sort by submission date descending).
        hidden (Optional[bool]): Filter alphas based on their visibility.
            - `True`: Only return hidden alphas.
            - `False`: Only return non-hidden alphas.
            If not provided, both hidden and non-hidden alphas are returned.

    Returns:
        Dict[str, Any]: A dictionary containing a list of alpha details under the 'results' key,
        along with pagination information. If an error occurs, it returns a dictionary with an 'error' key.
    """
    try:
        return brain_client.get_user_alphas(
            stage=stage, limit=limit, offset=offset, start_date=start_date,
            end_date=end_date, submission_start_date=submission_start_date,
            submission_end_date=submission_end_date, order=order, hidden=hidden
        )
    except Exception as e:
        return handle_tool_error(e, context="get_user_alphas")

@mcp.tool()
def get_user_profile(user_id: str = "self") -> Dict[str, Any]:
    """
    👤 Get user profile information.

    Args:
        user_id: User ID (default: "self" for current user)

    Returns:
        User profile data
    """
    try:
        return brain_client.get_user_profile(user_id)
    except Exception as e:
        return handle_tool_error(e, context="get_user_profile")

@mcp.tool()
def get_messages(limit: Optional[int] = None, offset: int = 0) -> Dict[str, Any]:
    """
    💬 Get messages for the current user with optional pagination.

    Args:
        limit: Maximum number of messages to return (e.g., 10 for top 10 messages)
        offset: Number of messages to skip (for pagination)

    Returns:
        Messages for the current user, optionally limited by count
    """
    try:
        return brain_client.get_messages(limit, offset)
    except Exception as e:
        return handle_tool_error(e, context="get_messages")

@mcp.tool()
def get_leaderboard(user_id: Optional[str] = None) -> Dict[str, Any]:
    """
    🏅 Get leaderboard data.

    Args:
        user_id: Optional user ID to filter results

    Returns:
        Leaderboard data
    """
    try:
        return brain_client.get_leaderboard(user_id)
    except Exception as e:
        return handle_tool_error(e, context="get_leaderboard")

@mcp.tool()
def get_events() -> Dict[str, Any]:
    """
    🏆 Get available events and competitions.

    Returns:
        Available events and competitions
    """
    try:
        return brain_client.get_events()
    except Exception as e:
        return handle_tool_error(e, context="get_events")

@mcp.tool()
def get_user_activities(user_id: str, grouping: Optional[str] = None) -> Dict[str, Any]:
    """Get user activity diversity data."""
    try:
        return brain_client.get_user_activities(user_id, grouping)
    except Exception as e:
        return handle_tool_error(e, context="get_user_activities")

@mcp.tool()
def get_user_competitions(user_id: Optional[str] = None) -> Dict[str, Any]:
    """Get list of competitions that the user is participating in."""
    try:
        return brain_client.get_user_competitions(user_id)
    except Exception as e:
        return handle_tool_error(e, context="get_user_competitions")

@mcp.tool()
def get_competition_details(competition_id: str) -> Dict[str, Any]:
    """Get detailed information about a specific competition."""
    try:
        return brain_client.get_competition_details(competition_id)
    except Exception as e:
        return handle_tool_error(e, context="get_competition_details")

@mcp.tool()
def get_competition_agreement(competition_id: str) -> Dict[str, Any]:
    """Get the rules, terms, and agreement for a specific competition."""
    try:
        return brain_client.get_competition_agreement(competition_id)
    except Exception as e:
        return handle_tool_error(e, context="get_competition_agreement")

@mcp.tool()
def get_pyramid_multipliers() -> Dict[str, Any]:
    """Get current pyramid multipliers showing BRAIN's encouragement levels."""
    try:
        return brain_client.get_pyramid_multipliers()
    except Exception as e:
        return handle_tool_error(e, context="get_pyramid_multipliers")

@mcp.tool()
def get_pyramid_alphas(start_date: Optional[str] = None,
                       end_date: Optional[str] = None) -> Dict[str, Any]:
    """Get user's current alpha distribution across pyramid categories."""
    try:
        return brain_client.get_pyramid_alphas(start_date, end_date)
    except Exception as e:
        return handle_tool_error(e, context="get_pyramid_alphas")
