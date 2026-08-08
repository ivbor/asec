"""Concrete built-in tool adapters.

Each module in this package owns one supported tool's execution behavior. The
dispatcher in `asec.tools.execution` selects a module after request validation,
permission checks, lock acquisition, and task-readiness gates have already run.
"""
