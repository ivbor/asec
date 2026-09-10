from __future__ import annotations

import argparse

from .core import add_task, complete_task, format_tasks, list_tasks


def main() -> None:
    parser = argparse.ArgumentParser(prog="todo")
    parser.add_argument("--store", default="todos.json")
    sub = parser.add_subparsers(required=True)

    add = sub.add_parser("add")
    add.add_argument("title")
    add.set_defaults(command="add")

    list_cmd = sub.add_parser("list")
    list_cmd.set_defaults(command="list")

    done = sub.add_parser("done")
    done.add_argument("task_id", type=int)
    done.set_defaults(command="done")

    args = parser.parse_args()
    if args.command == "add":
        task = add_task(args.store, args.title)
        print(f"added {task['id']}")
    elif args.command == "done":
        complete_task(args.store, args.task_id)
        print(f"completed {args.task_id}")
    else:
        print(format_tasks(list_tasks(args.store)))


if __name__ == "__main__":
    main()

