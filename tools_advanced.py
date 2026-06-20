from typing import Dict, List, Optional, Any, Union, Sequence
from app import mcp
from brain_mcp.client import brain_client
from config import load_config, save_config
from error_handler import handle_tool_error

@mcp.tool()
def get_platform_setting_options() -> Dict[str, Any]:
    """Discover valid simulation setting options (instrument types, regions, delays, universes, neutralization).

    Use this when a simulation request might contain an invalid/mismatched setting. If an AI or user supplies
    incorrect parameters (e.g., wrong region for an instrument type), call this tool to retrieve the authoritative
    option sets and correct the inputs before proceeding.

    Returns:
        A structured list of valid combinations and choice lists to validate or fix simulation settings.
    """
    try:
        return brain_client.get_platform_setting_options()
    except Exception as e:
        return handle_tool_error(e, context="get_platform_setting_options")

@mcp.tool()
def performance_comparison(alpha_id: str, team_id: Optional[str] = None,
                           competition: Optional[str] = None) -> Dict[str, Any]:
    """Get performance comparison data for an alpha."""
    try:
        return brain_client.performance_comparison(alpha_id, team_id, competition)
    except Exception as e:
        return handle_tool_error(e, context="performance_comparison")

@mcp.tool()
def expand_nested_data(data: List[Dict[str, Any]], preserve_original: bool = True) -> List[Dict[str, Any]]:
    """Flatten complex nested data structures into tabular format."""
    try:
        return brain_client.expand_nested_data(data, preserve_original)
    except Exception as e:
        return [handle_tool_error(e, context="expand_nested_data")]

@mcp.tool()
def get_documentation_page(page_id: str) -> Dict[str, Any]:
    """Retrieve detailed content of a specific documentation page/article."""
    try:
        return brain_client.get_documentation_page(page_id)
    except Exception as e:
        return handle_tool_error(e, context="get_documentation_page")

@mcp.tool()
def read_specific_documentation(page_id: str) -> Dict[str, Any]:
    """
    读取指定的文档页面内容。

    此工具是 get_documentation_page 的别名，用于兼容工作流中的调用。

    Args:
        page_id: 文档页面的 ID

    Returns:
        文档页面的详细内容
    """
    try:
        return brain_client.get_documentation_page(page_id)
    except Exception as e:
        return handle_tool_error(e, context="read_specific_documentation")

@mcp.tool()
def get_daily_and_quarterly_payment(email: str = "", password: str = "") -> Dict[str, Any]:
    """
    Get daily and quarterly payment information from WorldQuant BRAIN platform.

    This function retrieves both base payments (daily alpha performance payments) and
    other payments (competition rewards, quarterly payments, referrals, etc.).

    Args:
        email: Your BRAIN platform email address (optional if in config)
        password: Your BRAIN platform password (optional if in config)

    Returns:
        Dictionary containing base payment and other payment data with summaries and detailed records
    """
    try:
        config = load_config()
        credentials = config.get("credentials", {})
        email = email or credentials.get("email")
        # Password is never loaded from config for security.
        password = password
        if not email or not password:
            if brain_client.is_authenticated():
                pass  # Already authenticated, proceed to API calls below
            else:
                return {"error": "Authentication credentials not provided. Please authenticate first or provide password explicitly."}
        else:
            brain_client.authenticate(email, password)

        # Get base payments
        try:
            base_response = brain_client.session.get(f"{brain_client.base_url}/users/self/activities/base-payment")
            base_response.raise_for_status()
            base_payments = base_response.json()
        except Exception:
            base_payments = "no data"

        try:
            # Get other payments
            other_response = brain_client.session.get(f"{brain_client.base_url}/users/self/activities/other-payment")
            other_response.raise_for_status()
            other_payments = other_response.json()
        except Exception:
            other_payments = "no data"
        return {
            "base_payments": base_payments,
            "other_payments": other_payments
        }

    except Exception as e:
        return handle_tool_error(e, context="get_daily_and_quarterly_payment")

@mcp.tool()
def value_factor_trendScore(start_date: str, end_date: str) -> Dict[str, Any]:
    """Compute and return the diversity score for REGULAR alphas in a submission-date window.
    This function calculate the diversity of the users' submission, by checking the diversity, we can have a good understanding on the valuefactor's trend.
    This MCP tool wraps BrainApiClient.value_factor_trendScore and always uses submission dates (OS).

    Inputs:
        - start_date: ISO UTC start datetime (e.g. '2025-08-14T00:00:00Z')
        - end_date: ISO UTC end datetime (e.g. '2025-08-18T23:59:59Z')
        - p_max: optional integer total number of pyramid categories for normalization

    Returns: compact JSON with diversity_score, N, A, P, P_max, S_A, S_P, S_H, per_pyramid_counts
    """
    try:
        return brain_client.value_factor_trendScore(start_date=start_date, end_date=end_date)
    except Exception as e:
        return handle_tool_error(e, context="value_factor_trendScore")

@mcp.tool()
def lookINTO_SimError_message(locations: Sequence[str]) -> dict:
    """
    Fetch and parse error/status from multiple simulation locations (URLs).
    Args:
        locations: List of simulation result URLs (e.g., /simulations/{id})
    Returns:
        List of dicts with location, error message, and raw response
    """
    results = []
    for loc in locations:
        try:
            resp = brain_client.session.get(loc)
            if resp.status_code != 200:
                results.append({
                    "location": loc,
                    "error": f"HTTP {resp.status_code}",
                    "raw": resp.text
                })
                continue
            data = resp.json() if resp.text else {}
            # Try to extract error message or status
            error_msg = data.get("error") or data.get("message")
            # If alpha ID is missing, include that info
            if not data.get("alpha"):
                error_msg = error_msg or "Simulation did not get through, if you are running a multisimulation, check the other children location in your request"
            results.append({
                "location": loc,
                "error": error_msg,
                "raw": data
            })
        except Exception as e:
            results.append({
                "location": loc,
                "error": str(e),
                "raw": None
            })
    return {"results": results}

@mcp.tool()
def get_documentations() -> Dict[str, Any]:
    """
    📚 Get available documentations and learning materials.

    Returns:
        List of documentations
    """
    try:
        return brain_client.get_documentations()
    except Exception as e:
        return handle_tool_error(e, context="get_documentations")
