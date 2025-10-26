"""
Close API client package.

Expose the primary `CloseClient` class along with resource helpers and the MCP server entry point.
"""

from .client import CloseClient
from .mcp_server import CloseMCPServer, main as run_mcp_cli

__all__ = ["CloseClient", "CloseMCPServer", "run_mcp_cli"]
