from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.tracing import TraceContext

from ..common import approval_gate_result


def architecture_approval_gate_node(_conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    return approval_gate_result(state)
