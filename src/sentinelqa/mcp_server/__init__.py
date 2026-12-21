"""MCP server exposing SentinelQA's read-only QA tools.

Import `build_server` from `sentinelqa.mcp_server.server` (needs the optional `mcp` extra).
`SentinelQATools` and `RunStore` have no MCP dependency and are what the tests exercise most.
"""
from sentinelqa.mcp_server.store import RunStore
from sentinelqa.mcp_server.tools import SentinelQATools

__all__ = ["RunStore", "SentinelQATools"]
