import json
import subprocess
import sys

from todo_app import add_task, complete_task, list_tasks, load_tasks


def test_existing_add_list_done_behavior_still_works(tmp_path):
    store = tmp_path / "todos.json"
    first = add_task(store, "write docs")
    second = add_task(store, "ship cli")

    assert [task["title"] for task in list_tasks(store)] == ["write docs", "ship cli"]
    complete_task(store, first["id"])
    assert [task["id"] for task in list_tasks(store)] == [second["id"]]


def test_due_date_priority_sorting_and_filters(tmp_path):
    store = tmp_path / "todos.json"
    add_task(store, "low priority later", due_date="2026-02-01", priority="low")
    add_task(store, "high priority later", due_date="2026-02-01", priority="high")
    add_task(store, "medium priority sooner", due_date="2026-01-15", priority="medium")
    add_task(store, "no due date", priority="high")

    assert [task["title"] for task in list_tasks(store)] == [
        "medium priority sooner",
        "high priority later",
        "low priority later",
        "no due date",
    ]
    assert [task["title"] for task in list_tasks(store, priority="high")] == [
        "high priority later",
        "no due date",
    ]
    assert [task["title"] for task in list_tasks(store, overdue="2026-01-31")] == [
        "medium priority sooner",
    ]


def test_cli_accepts_due_priority_and_prints_metadata(tmp_path):
    store = tmp_path / "todos.json"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "todo_app",
            "--store",
            str(store),
            "add",
            "renew cert",
            "--due",
            "2026-03-10",
            "--priority",
            "high",
        ],
        check=True,
        text=True,
        capture_output=True,
    )

    output = subprocess.run(
        [sys.executable, "-m", "todo_app", "--store", str(store), "list"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout

    assert "renew cert" in output
    assert "2026-03-10" in output
    assert "high" in output


def test_legacy_records_without_new_fields_still_load(tmp_path):
    store = tmp_path / "todos.json"
    store.write_text(json.dumps([{"id": 1, "title": "legacy", "done": False}]), encoding="utf-8")

    loaded = load_tasks(store)
    assert loaded[0]["title"] == "legacy"
    assert [task["title"] for task in list_tasks(store)] == ["legacy"]

