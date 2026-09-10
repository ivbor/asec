from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def load_tasks(store_path: str | Path) -> list[dict[str, Any]]:
    path = Path(store_path)
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def save_tasks(store_path: str | Path, tasks: list[dict[str, Any]]) -> None:
    path = Path(store_path)
    path.write_text(json.dumps(tasks, indent=2), encoding="utf-8")


def add_task(store_path: str | Path, title: str) -> dict[str, Any]:
    tasks = load_tasks(store_path)
    task = {"id": _next_id(tasks), "title": title, "done": False}
    tasks.append(task)
    save_tasks(store_path, tasks)
    return task


def complete_task(store_path: str | Path, task_id: int) -> dict[str, Any]:
    tasks = load_tasks(store_path)
    for task in tasks:
        if task["id"] == task_id:
            task["done"] = True
            save_tasks(store_path, tasks)
            return task
    raise ValueError(f"task not found: {task_id}")


def list_tasks(store_path: str | Path, include_done: bool = False) -> list[dict[str, Any]]:
    tasks = load_tasks(store_path)
    if include_done:
        return tasks
    return [task for task in tasks if not task.get("done")]


def format_tasks(tasks: list[dict[str, Any]]) -> str:
    if not tasks:
        return "No tasks"
    lines = []
    for task in tasks:
        marker = "x" if task.get("done") else " "
        lines.append(f"{task['id']}. [{marker}] {task['title']}")
    return "\n".join(lines)


def _next_id(tasks: list[dict[str, Any]]) -> int:
    if not tasks:
        return 1
    return max(int(task["id"]) for task in tasks) + 1

