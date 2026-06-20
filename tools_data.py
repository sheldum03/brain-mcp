from typing import Dict, List, Optional, Any, Union, Sequence
from app import mcp
from brain_mcp.client import brain_client
from config import load_config, save_config
from error_handler import handle_tool_error

@mcp.tool()
def get_datasets(
    instrument_type: str = "EQUITY",
    region: str = "USA",
    delay: int = 1,
    universe: str = "TOP3000",
    theme: str = "false",
    search: Optional[str] = None,
) -> Dict[str, Any]:
    """
    📚 Get available datasets for research.

    Use this to discover what data is available for your alpha research.

    Args:
        instrument_type: Type of instruments (e.g., "EQUITY")
        region: Market region (e.g., "USA")
        delay: Data delay (0 or 1)
        universe: Universe of stocks (e.g., "TOP3000")
        theme: Theme filter

    Returns:
        Available datasets
    """
    try:
        return brain_client.get_datasets(instrument_type, region, delay, universe, theme, search)
    except Exception as e:
        return handle_tool_error(e, context="get_datasets")

@mcp.tool()
def get_datafields(
    instrument_type: str = "EQUITY",
    region: str = "USA",
    delay: int = 1,
    universe: str = "TOP3000",
    theme: str = "false",
    dataset_id: Optional[str] = None,
    data_type: str = "",
    search: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    """
    🔍 Get available data fields for alpha construction.

    Use this to find specific data fields you can use in your alpha formulas.

    Args:
        instrument_type: Type of instruments (e.g., "EQUITY")
        region: Market region (e.g., "USA")
        delay: Data delay (0 or 1)
        universe: Universe of stocks (e.g., "TOP3000")
        theme: Theme filter
        dataset_id: Specific dataset ID to filter by
        data_type: Type of data (e.g., "MATRIX",'VECTOR','GROUP')
        search: Search term to filter fields
        limit: Maximum fields to return
        offset: Pagination offset

    Returns:
        Available data fields
    """
    try:
        return brain_client.get_datafields(
            instrument_type, region, delay, universe, theme,
            dataset_id, data_type, search, limit, offset
        )
    except Exception as e:
        return handle_tool_error(e, context="get_datafields")

@mcp.tool()
def get_operators() -> Dict[str, Any]:
    """
    🔧 Get available operators for alpha creation.

    Returns:
        Dictionary containing operators list and count
    """
    try:
        operators = brain_client.get_operators()
        if isinstance(operators, list):
            return {"results": operators, "count": len(operators)}
        return operators
    except Exception as e:
        return handle_tool_error(e, context="get_operators")
