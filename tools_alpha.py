from typing import Dict, List, Optional, Any, Union, Sequence
from app import mcp
from brain_mcp.client import brain_client
from config import load_config, save_config
from error_handler import handle_tool_error

@mcp.tool()
def get_alpha_details(alpha_id: str) -> Dict[str, Any]:
    """
    📋 Get detailed information about an alpha.

    Args:
        alpha_id: The ID of the alpha to retrieve

    Returns:
        Detailed alpha information
    """
    try:
        return brain_client.get_alpha_details(alpha_id)
    except Exception as e:
        return handle_tool_error(e, context="get_alpha_details")

@mcp.tool()
def get_alpha_pnl(alpha_id: str) -> Dict[str, Any]:
    """
    📈 Get PnL (Profit and Loss) data for an alpha.

    Args:
        alpha_id: The ID of the alpha

    Returns:
        PnL data for the alpha
    """
    try:
        return brain_client.get_alpha_pnl(alpha_id)
    except Exception as e:
        return handle_tool_error(e, context="get_alpha_pnl")

@mcp.tool()
def submit_alpha(alpha_id: str) -> Dict[str, Any]:
    """
    📤 Submit an alpha for production.

    Use this when your alpha is ready for production deployment.

    Args:
        alpha_id: The ID of the alpha to submit

    Returns:
        Submission result
    """
    try:
        success = brain_client.submit_alpha(alpha_id)
        return {"success": success}
    except Exception as e:
        return handle_tool_error(e, context="submit_alpha")

@mcp.tool()
def check_correlation(alpha_id: str, correlation_type: str = "both", threshold: float = 0.7) -> Dict[str, Any]:
    """Check alpha correlation against production alphas, self alphas, or both."""
    try:
        return brain_client.check_correlation(alpha_id, correlation_type, threshold)
    except Exception as e:
        return handle_tool_error(e, context="check_correlation")

@mcp.tool()
def get_submission_check(alpha_id: str) -> Dict[str, Any]:
    """Comprehensive pre-submission check."""
    try:
        return brain_client.get_submission_check(alpha_id)
    except Exception as e:
        return handle_tool_error(e, context="get_submission_check")

@mcp.tool()
def set_alpha_properties(alpha_id: str, name: Optional[str] = None,
                         color: Optional[str] = None, tags: Optional[List[str]] = None,
                         selection_desc: str = "None", combo_desc: str = "None") -> Dict[str, Any]:
    """Update alpha properties (name, color, tags, descriptions)."""
    try:
        return brain_client.set_alpha_properties(alpha_id, name, color, tags, selection_desc, combo_desc)
    except Exception as e:
        return handle_tool_error(e, context="set_alpha_properties")

@mcp.tool()
def get_record_sets(alpha_id: str) -> Dict[str, Any]:
    """List available record sets for an alpha."""
    try:
        return brain_client.get_record_sets(alpha_id)
    except Exception as e:
        return handle_tool_error(e, context="get_record_sets")

@mcp.tool()
def get_record_set_data(alpha_id: str, record_set_name: str) -> Dict[str, Any]:
    """Get data from a specific record set."""
    try:
        return brain_client.get_record_set_data(alpha_id, record_set_name)
    except Exception as e:
        return handle_tool_error(e, context="get_record_set_data")

@mcp.tool()
def get_alpha_yearly_stats(alpha_id: str) -> Dict[str, Any]:
    """Get yearly statistics for an alpha."""
    try:
        return brain_client.get_alpha_yearly_stats(alpha_id)
    except Exception as e:
        return handle_tool_error(e, context="get_alpha_yearly_stats")
