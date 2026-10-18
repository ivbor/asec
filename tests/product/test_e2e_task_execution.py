from __future__ import annotations

import json
import asyncio
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path
from typing import Any

from asec.benchmarking import summarize_task_benchmark
from asec.code_intelligence import list_codebase_maps
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task, get_task
from asec.graph.main import run_main_tick_async
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.worker.worker_dispatcher import get_sprint_worker_run
from asec.worker.workers import get_worker_run


FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "e2e_tasks"
BENCHMARK_FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "benchmark_tasks"


def run_main_tick(*args, **kwargs):
    return asyncio.run(run_main_tick_async(*args, **kwargs))


class SingleTaskTeamLeadClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        parent = payload["parent_task"]
        return ModelResponse(
            content=json.dumps(
                {
                    "internal_tasks": [
                        {
                            "title": parent["title"],
                            "goal": parent["goal"],
                            "owned_paths": parent["owned_paths"],
                            "acceptance_criteria": parent["acceptance_criteria"],
                            "test_expectations": parent["test_expectations"],
                            "assigned_role": parent["owner_role"],
                        }
                    ]
                }
            ),
            exit_code=0,
            model="fixture-team-lead",
        )


class FixtureSolvingWorkerClient:
    def __init__(self, fixture_id: str, acceptance_criteria: list[str]) -> None:
        self.fixture_id = fixture_id
        self.acceptance_criteria = acceptance_criteria
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        prompt = json.loads(request.prompt)
        tool_traces = prompt.get("tool_loop", {}).get("tool_traces", [])
        if not tool_traces:
            return ModelResponse(
                content=json.dumps({"tool_execution_requests": _solution_tool_requests(self.fixture_id)}),
                exit_code=0,
                model="fixture-worker",
            )
        return ModelResponse(
            content=json.dumps(
                {
                    "tool_execution_requests": [],
                    "worker_result": {
                        "changed_files": _expected_changed_files(self.fixture_id),
                        "tests_run": ["pytest specs"],
                        "test_status": "passed",
                        "failures": [],
                        "acceptance_criteria_coverage": self.acceptance_criteria,
                        "notes": "fixture task completed through supervised tool requests",
                    },
                }
            ),
            exit_code=0,
            model="fixture-worker",
        )


class ClaimingWithoutEditWorkerClient:
    def __init__(self, acceptance_criteria: list[str]) -> None:
        self.acceptance_criteria = acceptance_criteria
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(
            content=json.dumps(
                {
                    "tool_execution_requests": [],
                    "worker_result": {
                        "changed_files": ["widget_status/core.py"],
                        "tests_run": ["python -m pytest specs"],
                        "test_status": "passed",
                        "failures": [],
                        "acceptance_criteria_coverage": self.acceptance_criteria,
                        "deliverables": [
                            {
                                "id": "D1",
                                "type": "code_change",
                                "description": "Fix inactive widget status formatting.",
                                "required": True,
                                "status": "satisfied",
                                "evidence": [
                                    {"type": "changed_file", "ref": "widget_status/core.py", "status": "passed"}
                                ],
                            },
                            {
                                "id": "D2",
                                "type": "test_change",
                                "description": "Add regression coverage for inactive widget status.",
                                "required": True,
                                "status": "satisfied",
                                "evidence": [
                                    {"type": "changed_file", "ref": "specs/spec_widget_status.py", "status": "passed"}
                                ],
                            },
                        ],
                        "notes": "Claims implementation was completed without requesting supervised edits.",
                    },
                }
            ),
            exit_code=0,
            model="fixture-worker",
        )


def test_asec_executes_all_e2e_task_fixtures(conn, config):
    _copy_worker_prompt(config)
    outcomes: dict[str, Any] = {}
    benchmark_records: list[dict[str, Any]] = []

    for fixture_name in ["simple_bug", "substantial_upgrade", "greenfield_from_scratch"]:
        started = time.perf_counter()
        fixture = _load_fixture(fixture_name)
        target_repo = _copy_target_repo(config.root, fixture_name)
        project_id = create_project(
            conn,
            config,
            ProjectCreate(fixture["title"], fixture["task"], str(target_repo)),
        )
        task_id = create_task(
            conn,
            config,
            TaskCreate(
                project_id=project_id,
                title=fixture["title"],
                goal=fixture["task"],
                owner_role="software_engineer",
                owned_paths=fixture["owned_paths"],
                acceptance_criteria=fixture["acceptance_criteria"],
                test_expectations=fixture["test_expectations"],
            ),
        )

        worker = FixtureSolvingWorkerClient(fixture["id"], fixture["acceptance_criteria"])
        result = run_main_tick(
            conn,
            config,
            project_id=project_id,
            dispatch_workers=True,
            client_factory=lambda worker=worker: worker,
            team_lead_client_factory=SingleTaskTeamLeadClient,
            isolate_worktrees=False,
            max_tool_rounds=8,
        )
        conn.commit()

        assert result.dispatch_result is not None
        assert result.dispatch_result.selected_task_ids == [task_id]
        task_result = result.dispatch_result.task_results[0]
        assert task_result.worker_subloop_status == "succeeded", task_result.__dict__
        assert task_result.failures == []
        assert sorted(task_result.changed_files) == sorted(_expected_changed_files(fixture["id"]))
        assert get_task(conn, task_id)["status"] == "needs_review"
        worker_run = get_worker_run(conn, task_result.worker_run_id)

        rescan = run_main_tick(conn, config, project_id=project_id)
        conn.commit()
        assert any(action.action_type == "code_map.scan" for action in rescan.actions)
        assert list_codebase_maps(conn, project_id=project_id)[0]["status"] == "ready"
        sprint_run = get_sprint_worker_run(conn, result.dispatch_result.sprint_worker_run_id)
        assert sprint_run["status"] == "completed"

        completed = subprocess.run(
            [sys.executable, "-m", "pytest", "specs"],
            cwd=target_repo,
            text=True,
            capture_output=True,
            check=False,
        )
        assert completed.returncode == 0, completed.stdout + completed.stderr
        outcomes[fixture_name] = sorted(task_result.changed_files)
        benchmark_records.append(
            {
                "fixture_id": fixture["id"],
                "kind": fixture["kind"],
                "passed": completed.returncode == 0,
                "duration_ms": round((time.perf_counter() - started) * 1000),
                "model_invocations": len(task_result.model_invocation_ids),
                "tool_requests": len(worker_run["tool_request_ids"]),
                "changed_files": sorted(task_result.changed_files),
            }
        )

    assert outcomes == {
        "simple_bug": ["invoice_math/discounts.py"],
        "substantial_upgrade": ["todo_app/__main__.py", "todo_app/core.py"],
        "greenfield_from_scratch": sorted([
            "README.md",
            "expense_splitter/__init__.py",
            "expense_splitter/__main__.py",
            "expense_splitter/core.py",
        ]),
    }
    benchmark = summarize_task_benchmark(benchmark_records)
    assert benchmark["task_count"] == 3
    assert benchmark["passed"] == 3
    assert benchmark["failed"] == 0
    assert benchmark["pass_rate"] == 1.0
    assert benchmark["totals"]["model_invocations"] == 3
    assert benchmark["totals"]["changed_files"] == 7
    assert benchmark["by_kind"] == {
        "greenfield_from_client_description": {"total": 1, "passed": 1, "failed": 0},
        "simple_bugfix": {"total": 1, "passed": 1, "failed": 0},
        "substantial_upgrade": {"total": 1, "passed": 1, "failed": 0},
    }


def test_benchmark_rejects_implementation_claim_without_supervised_edits(conn, config):
    _copy_worker_prompt(config)
    fixture = _load_benchmark_fixture("implementation_requires_supervised_edit")
    target_repo = _copy_benchmark_target_repo(config.root, "implementation_requires_supervised_edit")
    project_id = create_project(
        conn,
        config,
        ProjectCreate(fixture["title"], fixture["task"], str(target_repo)),
    )
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title=fixture["title"],
            goal=fixture["task"],
            owner_role="software_engineer",
            owned_paths=fixture["owned_paths"],
            acceptance_criteria=fixture["acceptance_criteria"],
            test_expectations=fixture["test_expectations"],
        ),
    )
    worker = ClaimingWithoutEditWorkerClient(fixture["acceptance_criteria"])

    result = run_main_tick(
        conn,
        config,
        project_id=project_id,
        dispatch_workers=True,
        client_factory=lambda: worker,
        team_lead_client_factory=SingleTaskTeamLeadClient,
        isolate_worktrees=False,
        max_tool_rounds=3,
    )
    conn.commit()

    assert result.dispatch_result is not None
    task_result = result.dispatch_result.task_results[0]
    assert task_result.worker_subloop_status == "failed"
    assert task_result.changed_files == []
    assert any("result_contract_error" in failure for failure in task_result.failures)
    assert get_task(conn, task_id)["status"] != "needs_review"

    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "specs"],
        cwd=target_repo,
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode != 0

    benchmark = summarize_task_benchmark(
        [
            {
                "fixture_id": fixture["id"],
                "kind": fixture["kind"],
                "passed": task_result.worker_subloop_status == "succeeded",
                "duration_ms": 0,
                "model_invocations": len(task_result.model_invocation_ids),
                "tool_requests": len(get_worker_run(conn, task_result.worker_run_id)["tool_request_ids"]),
                "changed_files": sorted(task_result.changed_files),
            }
        ]
    )
    assert benchmark["failed"] == 1
    assert benchmark["totals"]["changed_files"] == 0


def _copy_worker_prompt(config) -> None:
    source = Path(__file__).resolve().parents[2] / "prompts" / "general_software_engineer.md"
    (config.prompts_dir / "general_software_engineer.md").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")


def _load_fixture(fixture_name: str) -> dict[str, Any]:
    return json.loads((FIXTURE_ROOT / fixture_name / "task.json").read_text(encoding="utf-8"))


def _load_benchmark_fixture(fixture_name: str) -> dict[str, Any]:
    return json.loads((BENCHMARK_FIXTURE_ROOT / fixture_name / "task.json").read_text(encoding="utf-8"))


def _copy_target_repo(root: Path, fixture_name: str) -> Path:
    source = FIXTURE_ROOT / fixture_name / "target_repo"
    target = root / f"{fixture_name}_repo"
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    return target


def _copy_benchmark_target_repo(root: Path, fixture_name: str) -> Path:
    source = BENCHMARK_FIXTURE_ROOT / fixture_name / "target_repo"
    target = root / f"{fixture_name}_repo"
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    return target


def _solution_tool_requests(fixture_id: str) -> list[dict[str, Any]]:
    requests = [{"tool_name": "write_file", "arguments": item, "working_directory": "."} for item in _solution_files(fixture_id)]
    python = Path(sys.executable).with_name("python3.13")
    if not python.exists():
        python = Path(sys.executable)
    requests.append(
        {
            "tool_name": "test_command",
            "arguments": {"command": [str(python), "-m", "pytest", "specs"], "timeout_seconds": 30},
            "working_directory": ".",
        }
    )
    return requests


def _solution_files(fixture_id: str) -> list[dict[str, str]]:
    if fixture_id == "simple_bug_discount_math":
        return [
            {
                "path": "invoice_math/discounts.py",
                "content": textwrap.dedent(
                    """
                    from __future__ import annotations


                    def apply_discount(subtotal: float, discount: float, kind: str = "percent") -> float:
                        if subtotal < 0:
                            raise ValueError("subtotal must be non-negative")
                        if discount < 0:
                            raise ValueError("discount must be non-negative")
                        if kind == "fixed":
                            return max(0.0, subtotal - discount)
                        if kind == "percent":
                            return max(0.0, subtotal - (subtotal * discount / 100.0))
                        raise ValueError(f"unknown discount kind: {kind}")


                    def invoice_total(line_items: list[float], discount: float = 0.0, kind: str = "percent") -> float:
                        subtotal = sum(line_items)
                        return round(apply_discount(subtotal, discount, kind), 2)
                    """
                ).lstrip(),
            }
        ]
    if fixture_id == "substantial_upgrade_todo_cli":
        return [
            {
                "path": "todo_app/core.py",
                "content": textwrap.dedent(
                    """
                    from __future__ import annotations

                    import json
                    from datetime import date
                    from pathlib import Path
                    from typing import Any


                    PRIORITIES = {"high": 0, "medium": 1, "low": 2}


                    def load_tasks(store_path: str | Path) -> list[dict[str, Any]]:
                        path = Path(store_path)
                        if not path.exists():
                            return []
                        tasks = json.loads(path.read_text(encoding="utf-8"))
                        for index, task in enumerate(tasks):
                            task.setdefault("_created_order", index)
                        return tasks


                    def save_tasks(store_path: str | Path, tasks: list[dict[str, Any]]) -> None:
                        path = Path(store_path)
                        persisted = []
                        for task in tasks:
                            row = {key: value for key, value in task.items() if key != "_created_order"}
                            persisted.append(row)
                        path.write_text(json.dumps(persisted, indent=2), encoding="utf-8")


                    def add_task(
                        store_path: str | Path,
                        title: str,
                        *,
                        due_date: str | None = None,
                        priority: str | None = None,
                    ) -> dict[str, Any]:
                        if priority is not None and priority not in PRIORITIES:
                            raise ValueError("priority must be low, medium, or high")
                        tasks = load_tasks(store_path)
                        task = {
                            "id": _next_id(tasks),
                            "title": title,
                            "done": False,
                            "_created_order": len(tasks),
                        }
                        if due_date is not None:
                            date.fromisoformat(due_date)
                            task["due_date"] = due_date
                        if priority is not None:
                            task["priority"] = priority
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


                    def list_tasks(
                        store_path: str | Path,
                        include_done: bool = False,
                        *,
                        priority: str | None = None,
                        overdue: str | None = None,
                    ) -> list[dict[str, Any]]:
                        if priority is not None and priority not in PRIORITIES:
                            raise ValueError("priority must be low, medium, or high")
                        overdue_date = date.fromisoformat(overdue) if overdue is not None else None
                        tasks = load_tasks(store_path)
                        if not include_done:
                            tasks = [task for task in tasks if not task.get("done")]
                        if priority is not None:
                            tasks = [task for task in tasks if task.get("priority") == priority]
                        if overdue_date is not None:
                            tasks = [
                                task
                                for task in tasks
                                if task.get("due_date") is not None and date.fromisoformat(task["due_date"]) < overdue_date
                            ]
                        return sorted(tasks, key=_sort_key)


                    def format_tasks(tasks: list[dict[str, Any]]) -> str:
                        if not tasks:
                            return "No tasks"
                        lines = []
                        for task in tasks:
                            marker = "x" if task.get("done") else " "
                            metadata = []
                            if task.get("due_date"):
                                metadata.append(f"due {task['due_date']}")
                            if task.get("priority"):
                                metadata.append(f"priority {task['priority']}")
                            suffix = f" ({', '.join(metadata)})" if metadata else ""
                            lines.append(f"{task['id']}. [{marker}] {task['title']}{suffix}")
                        return "\\n".join(lines)


                    def _sort_key(task: dict[str, Any]) -> tuple[str, int, int]:
                        due_date = str(task.get("due_date") or "9999-12-31")
                        priority = PRIORITIES.get(str(task.get("priority") or "low"), 2)
                        return due_date, priority, int(task.get("_created_order", task.get("id", 0)))


                    def _next_id(tasks: list[dict[str, Any]]) -> int:
                        if not tasks:
                            return 1
                        return max(int(task["id"]) for task in tasks) + 1
                    """
                ).lstrip(),
            },
            {
                "path": "todo_app/__main__.py",
                "content": textwrap.dedent(
                    """
                    from __future__ import annotations

                    import argparse

                    from .core import add_task, complete_task, format_tasks, list_tasks


                    def main() -> None:
                        parser = argparse.ArgumentParser(prog="todo")
                        parser.add_argument("--store", default="todos.json")
                        sub = parser.add_subparsers(required=True)

                        add = sub.add_parser("add")
                        add.add_argument("title")
                        add.add_argument("--due")
                        add.add_argument("--priority", choices=["low", "medium", "high"])
                        add.set_defaults(command="add")

                        list_cmd = sub.add_parser("list")
                        list_cmd.add_argument("--priority", choices=["low", "medium", "high"])
                        list_cmd.add_argument("--overdue")
                        list_cmd.set_defaults(command="list")

                        done = sub.add_parser("done")
                        done.add_argument("task_id", type=int)
                        done.set_defaults(command="done")

                        args = parser.parse_args()
                        if args.command == "add":
                            task = add_task(args.store, args.title, due_date=args.due, priority=args.priority)
                            print(f"added {task['id']}")
                        elif args.command == "done":
                            complete_task(args.store, args.task_id)
                            print(f"completed {args.task_id}")
                        else:
                            print(format_tasks(list_tasks(args.store, priority=args.priority, overdue=args.overdue)))


                    if __name__ == "__main__":
                        main()
                    """
                ).lstrip(),
            },
        ]
    if fixture_id == "parent_worker_profile_cli":
        return [
            {
                "path": "profile_store/core.py",
                "content": textwrap.dedent(
                    """
                    from __future__ import annotations


                    def normalize_profile(name: str, tags: list[str]) -> dict[str, object]:
                        normalized_name = name.strip()
                        if not normalized_name:
                            raise ValueError("name must not be empty")
                        normalized_tags = []
                        for tag in tags:
                            normalized = tag.strip().lower()
                            if normalized and normalized not in normalized_tags:
                                normalized_tags.append(normalized)
                        return {"name": normalized_name, "tags": normalized_tags}
                    """
                ).lstrip(),
            },
            {
                "path": "profile_store/__init__.py",
                "content": "from .core import normalize_profile\n\n__all__ = ['normalize_profile']\n",
            },
            {
                "path": "profile_store/__main__.py",
                "content": textwrap.dedent(
                    """
                    from __future__ import annotations

                    import argparse
                    import json

                    from .core import normalize_profile


                    def main() -> None:
                        parser = argparse.ArgumentParser()
                        parser.add_argument("--name", required=True)
                        parser.add_argument("--tag", action="append", default=[])
                        args = parser.parse_args()
                        print(json.dumps(normalize_profile(args.name, args.tag), sort_keys=True))


                    if __name__ == "__main__":
                        main()
                    """
                ).lstrip(),
            },
        ]
    if fixture_id == "greenfield_expense_splitter":
        return [
            {
                "path": "expense_splitter/__init__.py",
                "content": "from .core import split_expenses\n\n__all__ = [\"split_expenses\"]\n",
            },
            {
                "path": "expense_splitter/core.py",
                "content": textwrap.dedent(
                    """
                    from __future__ import annotations

                    from decimal import Decimal, ROUND_HALF_UP
                    from typing import Any


                    CENT = Decimal("0.01")


                    def split_expenses(participants: list[str], expenses: list[dict[str, Any]]) -> dict[str, Any]:
                        _validate_participants(participants)
                        paid = {person: Decimal("0.00") for person in participants}
                        for expense in expenses:
                            payer = str(expense.get("payer", ""))
                            if payer not in paid:
                                raise ValueError(f"unknown payer: {payer}")
                            amount = _money(expense.get("amount"))
                            if amount < 0:
                                raise ValueError("expense amount must be non-negative")
                            paid[payer] += amount

                        total = sum(paid.values(), Decimal("0.00"))
                        shares = _equal_shares(total, len(participants))
                        balances_decimal = {
                            person: (paid[person] - shares[index]).quantize(CENT)
                            for index, person in enumerate(participants)
                        }
                        settlements = _settlements(balances_decimal)
                        return {
                            "balances": {person: float(amount) for person, amount in balances_decimal.items()},
                            "settlements": settlements,
                        }


                    def _validate_participants(participants: list[str]) -> None:
                        if not participants:
                            raise ValueError("participants are required")
                        if any(not isinstance(person, str) or not person.strip() for person in participants):
                            raise ValueError("participant names must be non-empty strings")
                        if len(set(participants)) != len(participants):
                            raise ValueError("participant names must be unique")


                    def _money(value: Any) -> Decimal:
                        try:
                            return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)
                        except Exception as exc:
                            raise ValueError("amount must be numeric") from exc


                    def _equal_shares(total: Decimal, count: int) -> list[Decimal]:
                        base = (total / count).quantize(CENT, rounding=ROUND_HALF_UP)
                        shares = [base for _ in range(count)]
                        delta = total - sum(shares, Decimal("0.00"))
                        index = count - 1
                        while delta != 0:
                            step = CENT if delta > 0 else -CENT
                            shares[index] += step
                            delta -= step
                            index = (index - 1) % count
                        return shares


                    def _settlements(balances: dict[str, Decimal]) -> list[dict[str, Any]]:
                        debtors = [[person, -amount] for person, amount in balances.items() if amount < 0]
                        creditors = [[person, amount] for person, amount in balances.items() if amount > 0]
                        debtors.sort(key=lambda item: (-item[1], item[0]))
                        creditors.sort(key=lambda item: (-item[1], item[0]))
                        settlements = []
                        debtor_index = 0
                        creditor_index = 0
                        while debtor_index < len(debtors) and creditor_index < len(creditors):
                            debtor, owed = debtors[debtor_index]
                            creditor, due = creditors[creditor_index]
                            amount = min(owed, due).quantize(CENT)
                            settlements.append({"from": debtor, "to": creditor, "amount": float(amount)})
                            debtors[debtor_index][1] -= amount
                            creditors[creditor_index][1] -= amount
                            if debtors[debtor_index][1] == 0:
                                debtor_index += 1
                            if creditors[creditor_index][1] == 0:
                                creditor_index += 1
                        return settlements
                    """
                ).lstrip(),
            },
            {
                "path": "expense_splitter/__main__.py",
                "content": textwrap.dedent(
                    """
                    from __future__ import annotations

                    import json
                    import sys
                    from pathlib import Path

                    from .core import split_expenses


                    def main() -> None:
                        if len(sys.argv) != 2:
                            print("usage: python -m expense_splitter input.json", file=sys.stderr)
                            raise SystemExit(2)
                        try:
                            payload = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
                            result = split_expenses(payload.get("participants", []), payload.get("expenses", []))
                        except Exception as exc:
                            print(f"error: {exc}", file=sys.stderr)
                            raise SystemExit(1) from exc
                        print(json.dumps(result, sort_keys=True))


                    if __name__ == "__main__":
                        main()
                    """
                ).lstrip(),
            },
            {
                "path": "README.md",
                "content": textwrap.dedent(
                    """
                    # Expense Splitter

                    Compute equal-share balances and settlement transfers for trip expenses.

                    ```python
                    from expense_splitter import split_expenses

                    result = split_expenses(
                        ["Ada", "Linus"],
                        [{"payer": "Ada", "amount": 20.0, "description": "taxi"}],
                    )
                    ```

                    CLI:

                    ```bash
                    python -m expense_splitter input.json
                    ```
                    """
                ).lstrip(),
            },
        ]
    raise AssertionError(f"unknown fixture id: {fixture_id}")


def _expected_changed_files(fixture_id: str) -> list[str]:
    return [item["path"] for item in _solution_files(fixture_id)]
