"""
WorldQuant BRAIN MCP Server Package
A comprehensive Model Context Protocol (MCP) server for WorldQuant BRAIN platform integration.
"""

from config import load_config, save_config, _resolve_config_path
from brain_mcp.client import brain_client

__all__ = ['load_config', 'save_config', '_resolve_config_path', 'brain_client']
