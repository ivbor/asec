from __future__ import annotations

from pathlib import Path
from typing import Iterable


PATH_MARKERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("tests/benchmarking/", ("product",)),
    ("tests/control_plane/", ("integration",)),
    ("tests/graph/", ("integration",)),
    ("tests/integration/", ("integration",)),
    ("tests/interfaces/test_gui.py", ("contract", "gui")),
    ("tests/interfaces/", ("contract",)),
    ("tests/model_calls/", ("contract",)),
    ("tests/product/", ("product",)),
    ("tests/prompt_contracts/", ("contract",)),
    ("tests/storage/test_postgres_adapter.py", ("postgres",)),
)
MODEL_REPLAY_NAMES = ("replay",)
MODEL_DRY_RUN_NAMES = ("dry_run", "static")
LIVE_MODEL_FILE_MARKERS = ("live_model_calls", "test_live_")


def classify_test_item(path: str, item_name: str, *, postgres_backend: bool = False) -> set[str]:
    markers = set(_path_markers(path))
    markers.update(_live_file_markers(path))
    markers.update(_model_call_markers(path, item_name))
    markers.update(_fallback_gate_markers(path))
    if postgres_backend:
        markers.add("postgres")
    return markers


def relative_node_path(root: Path, path: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def _path_markers(path: str) -> Iterable[str]:
    for prefix, marker_names in PATH_MARKERS:
        if path.startswith(prefix):
            yield from marker_names


def _model_call_markers(path: str, item_name: str) -> Iterable[str]:
    if not path.startswith("tests/model_calls/"):
        return
    file_name = Path(path).name
    lowered_name = item_name.lower()
    if any(marker in file_name for marker in LIVE_MODEL_FILE_MARKERS):
        yield "live_model"
        yield "slow"
    if any(marker in lowered_name for marker in MODEL_REPLAY_NAMES):
        yield "replay_model"
    if any(marker in lowered_name for marker in MODEL_DRY_RUN_NAMES):
        yield "dry_run_model"


def _live_file_markers(path: str) -> Iterable[str]:
    if "/test_live_" in f"/{path}" or path.endswith("_live_model_calls.py"):
        yield "live_model"
        yield "slow"


def _fallback_gate_markers(path: str) -> Iterable[str]:
    if path.startswith(("tests/integration/", "tests/product/")):
        yield "slow"
        return
    if path.startswith(("tests/benchmarking/",)):
        yield "slow"
        return
    if not path.startswith("tests/"):
        return
    if not any(path.startswith(prefix) for prefix, _markers in PATH_MARKERS):
        yield "unit"
