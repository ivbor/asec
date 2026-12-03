from __future__ import annotations

import argparse

from .a2a import register_a2a_commands
from .api import register_api_commands
from .architecture import register_architecture_commands
from .artifacts import register_artifact_commands
from .code_audit import register_code_audit_commands
from .code_map import register_code_map_commands
from .core import register_core_commands, register_database_commands
from .control_plane import register_control_plane_commands
from .inspection import register_inspection_commands, register_runtime_log_inspection_commands
from .lead import register_lead_commands
from .mcp import register_mcp_commands
from .pm import register_pm_commands
from .plugins import register_plugin_commands
from .review import register_review_commands
from .setup import register_setup_commands
from .sprint import register_sprint_commands
from .tool_gaps import register_tool_gap_commands
from .tools import register_tool_commands
from .workflow import register_workflow_commands


def register_public_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    register_core_commands(sub)
    register_workflow_commands(sub)
    register_api_commands(sub)
    register_a2a_commands(sub)
    register_mcp_commands(sub)
    register_tool_gap_commands(sub)
    register_plugin_commands(sub)
    register_architecture_commands(sub)


def register_debug_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    register_pm_commands(sub)
    register_control_plane_commands(sub)
    register_setup_commands(sub)
    register_tool_commands(sub)
    register_inspection_commands(sub)
    register_lead_commands(sub)
    register_code_map_commands(sub)
    register_architecture_commands(sub)
    register_sprint_commands(sub)
    register_runtime_log_inspection_commands(sub)
    register_review_commands(sub)
    register_code_audit_commands(sub)
    register_artifact_commands(sub)
def register_debug_namespace_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    debug = sub.add_parser("debug")
    debug_sub = debug.add_subparsers()
    register_database_commands(debug_sub)
    register_debug_commands(debug_sub)
