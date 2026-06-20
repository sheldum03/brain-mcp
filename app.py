"""Central MCP application instance for brain-mcp server."""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP(
    "brain-platform-mcp",
    "A server for interacting with the WorldQuant BRAIN platform",
)
