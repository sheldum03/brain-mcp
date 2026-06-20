#!/usr/bin/env python3
"""WorldQuant BRAIN MCP Server Entry Point."""

import os
import sys

# Allow direct execution from the project root: python server.py
CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
if CURRENT_DIR not in sys.path:
    sys.path.insert(0, CURRENT_DIR)

# Import the MCP instance and brain_client
from app import mcp
from brain_mcp.client import brain_client

# Import config utilities
from config import load_config, save_config, _resolve_config_path

# Import all tool modules to register MCP tools
import tools_auth
import tools_simulation
import tools_alpha
import tools_data
import tools_user
import tools_forum
import tools_advanced
import tools_research

if __name__ == "__main__":
    print("Starting brain-mcp server (modular entry)...")
    mcp.run()
