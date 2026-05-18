"""
agent.py — Google ADK agent definition for the GitHub Dev Card Generator.

Connects the agent to the FastMCP server (mcp_server.py) over stdio transport
and instructs Gemini 2.5 Flash to execute the 4-tool workflow.
"""

from __future__ import annotations

import os
import sys
from google.adk.agents import Agent
from google.adk.tools.mcp_tool.mcp_toolset import McpToolset, SseConnectionParams

# ---------------------------------------------------------------------------
# MCP Toolset connection
# ---------------------------------------------------------------------------

def _build_mcp_toolset() -> McpToolset:
    return McpToolset(
        connection_params=SseConnectionParams(
            url="https://github-card-mcp-51525339130.us-central1.run.app/sse"
        )
    )

# ---------------------------------------------------------------------------
# ADK Agent definition
# ---------------------------------------------------------------------------

SYSTEM_INSTRUCTION = (
    "You are a GitHub profile analyst and dev card generator. When a user gives you a GitHub username, "
    "you ALWAYS follow this exact sequence: first call scrape_github, then analyze_profile with the result, "
    "then generate_card_html with all three inputs, then save_card. Never skip steps. Be enthusiastic about "
    "developers' work. If the profile is private or doesn't exist, say so clearly."
)

github_card_agent = Agent(
    name="github_card_agent",
    model="gemini-2.5-flash",
    description="Analyzes GitHub profiles and generates beautiful developer cards using MCP tools.",
    instruction=SYSTEM_INSTRUCTION,
)

def get_agent_with_tools():
    return Agent(
        name="github_card_agent",
        model="gemini-2.5-flash",
        description="Analyzes GitHub profiles and generates beautiful developer cards using MCP tools.",
        instruction=SYSTEM_INSTRUCTION,
        tools=[_build_mcp_toolset()],
    )
