#!/usr/bin/env python3
"""Remove local Codex sessions whose final assistant message is valid JSON.

Runs in preview mode unless --apply is provided. Applied removals are backed up
to /tmp by default so the original rollout files remain recoverable.
"""

from __future__ import annotations

import argparse
from collections.abc import Iterable
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sqlite3
import tarfile


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--codex-home",
        type=Path,
        default=Path.home() / ".codex",
        help="Codex data directory (default: ~/.codex)",
    )
    parser.add_argument("--apply", action="store_true", help="Delete matches after creating a backup.")
    parser.add_argument("--no-backup", action="store_true", help="Skip the backup archive; requires --apply.")
    return parser.parse_args()


def final_assistant_text(rollout_path: Path) -> str | None:
    final_text: str | None = None
    with rollout_path.open(encoding="utf-8", errors="replace") as source:
        for line in source:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            payload = record.get("payload") or {}
            if (
                record.get("type") != "response_item"
                or payload.get("type") != "message"
                or payload.get("role") != "assistant"
            ):
                continue
            texts = []
            for item in payload.get("content") or []:
                if not isinstance(item, dict):
                    continue
                text = item.get("text") if isinstance(item.get("text"), str) else item.get("output_text")
                if isinstance(text, str):
                    texts.append(text)
            if texts:
                final_text = "\n".join(texts).strip()
    return final_text


def matching_sessions(codex_home: Path) -> list[dict[str, object]]:
    state_db = codex_home / "state_5.sqlite"
    sessions_root = codex_home / "sessions"
    if not state_db.exists():
        raise FileNotFoundError(f"Missing Codex state database: {state_db}")

    con = sqlite3.connect(state_db)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("select id, rollout_path, source, cwd from threads order by created_at").fetchall()
    finally:
        con.close()

    matches = []
    for row in rows:
        rollout_path = Path(row["rollout_path"] or "")
        if not rollout_path.exists() or sessions_root not in rollout_path.parents:
            continue
        text = final_assistant_text(rollout_path)
        if not text:
            continue
        try:
            value = json.loads(text)
        except (json.JSONDecodeError, TypeError):
            continue
        if isinstance(value, (dict, list)):
            matches.append(
                {
                    "id": row["id"],
                    "source": row["source"],
                    "cwd": row["cwd"],
                    "path": str(rollout_path),
                    "size_bytes": rollout_path.stat().st_size,
                    "final_json_kind": "object" if isinstance(value, dict) else "array",
                }
            )
    return matches


def delete_rows(db_path: Path, mappings: Iterable[tuple[str, str]], ids: list[str]) -> dict[str, int]:
    if not db_path.exists():
        return {}
    placeholders = ",".join("?" for _ in ids)
    con = sqlite3.connect(db_path)
    try:
        tables = {row[0] for row in con.execute("select name from sqlite_master where type='table'")}
        counts = {}
        for table, column in mappings:
            if table in tables:
                counts[table] = con.execute(f"delete from {table} where {column} in ({placeholders})", ids).rowcount
        con.commit()
        con.execute("vacuum")
        return counts
    finally:
        con.close()


def filter_jsonl(path: Path, key: str, ids: set[str]) -> int:
    if not path.exists():
        return 0
    temporary = path.with_suffix(path.suffix + ".prune-tmp")
    removed = 0
    with path.open("r", encoding="utf-8", errors="replace") as source, temporary.open("w", encoding="utf-8") as destination:
        for line in source:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                destination.write(line)
                continue
            if record.get(key) in ids:
                removed += 1
            else:
                destination.write(line)
    os.replace(temporary, path)
    return removed


def remove_matches(codex_home: Path, matches: list[dict[str, object]], backup: bool) -> dict[str, object]:
    ids = [str(match["id"]) for match in matches]
    ids_set = set(ids)
    paths = [Path(str(match["path"])) for match in matches]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    manifest = Path("/tmp") / f"codex-pruned-last-json-sessions-{stamp}.manifest.json"
    backup_path: Path | None = None
    if backup:
        backup_path = Path("/tmp") / f"codex-pruned-last-json-sessions-{stamp}.tar.gz"
        manifest.write_text(json.dumps({"criteria": "final assistant response parses as JSON", "sessions": matches}, indent=2))
        with tarfile.open(backup_path, "w:gz") as archive:
            archive.add(manifest, arcname=manifest.name)
            for path in paths:
                archive.add(path, arcname=str(path.relative_to(codex_home)))

    state_db = codex_home / "state_5.sqlite"
    state_counts = delete_rows(state_db, [("thread_attachments", "thread_id"), ("thread_dynamic_tools", "thread_id")], ids)
    placeholders = ",".join("?" for _ in ids)
    con = sqlite3.connect(state_db)
    try:
        tables = {row[0] for row in con.execute("select name from sqlite_master where type='table'")}
        if "thread_spawn_edges" in tables:
            state_counts["thread_spawn_edges"] = con.execute(
                f"delete from thread_spawn_edges where parent_thread_id in ({placeholders}) or child_thread_id in ({placeholders})",
                ids + ids,
            ).rowcount
        state_counts["threads"] = con.execute(f"delete from threads where id in ({placeholders})", ids).rowcount
        con.commit()
        con.execute("vacuum")
    finally:
        con.close()

    related = {}
    for name, mappings in {
        "thread_history_1.sqlite": [("thread_history_projection_state", "thread_id"), ("thread_items", "thread_id"), ("thread_realtime_items", "thread_id"), ("thread_turns", "thread_id")],
        "logs_2.sqlite": [("logs", "thread_id")],
        "goals_1.sqlite": [("thread_goal_continuation_deferrals", "thread_id"), ("thread_goals", "thread_id")],
        "queue_1.sqlite": [("queued_items", "thread_id"), ("queued_thread_revisions", "thread_id")],
    }.items():
        related[name] = delete_rows(codex_home / name, mappings, ids)

    history_removed = filter_jsonl(codex_home / "history.jsonl", "session_id", ids_set)
    index_removed = filter_jsonl(codex_home / "session_index.jsonl", "id", ids_set)
    bytes_removed = 0
    for path in paths:
        if path.exists():
            bytes_removed += path.stat().st_size
            path.unlink()
    for directory in sorted({path.parent for path in paths}, key=lambda path: len(path.parts), reverse=True):
        try:
            directory.rmdir()
        except OSError:
            pass

    return {
        "removed_sessions": len(ids),
        "removed_bytes": bytes_removed,
        "backup_path": str(backup_path) if backup_path else None,
        "manifest_path": str(manifest) if backup else None,
        "state_counts": state_counts,
        "related_counts": related,
        "history_jsonl_removed": history_removed,
        "session_index_removed": index_removed,
    }


def main() -> None:
    args = parse_args()
    if args.no_backup and not args.apply:
        raise SystemExit("--no-backup requires --apply")
    codex_home = args.codex_home.expanduser().resolve()
    matches = matching_sessions(codex_home)
    preview = {
        "matching_sessions": len(matches),
        "matching_bytes": sum(int(match["size_bytes"]) for match in matches),
        "mode": "apply" if args.apply else "preview",
    }
    print(json.dumps(preview, indent=2))
    if args.apply and matches:
        print(json.dumps(remove_matches(codex_home, matches, backup=not args.no_backup), indent=2))


if __name__ == "__main__":
    main()
