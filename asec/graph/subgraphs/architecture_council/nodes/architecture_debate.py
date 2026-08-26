from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.tracing import TraceContext

from ..common import planning_node_result


def architecture_debate_node(_conn: DatabaseConnection, _context: TraceContext, _state: GraphState) -> NodeResult:
    return planning_node_result("architecture_debate")
