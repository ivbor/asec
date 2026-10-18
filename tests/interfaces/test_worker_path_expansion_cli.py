import asyncio
import json

from asec.cli import build_parser
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.worker.models import WorkerRunCreate
from asec.worker.path_expansions import (
    PathExpansionRequestCreate,
    create_path_expansion_request,
    review_path_expansion_request,
)
from asec.worker.workers import create_worker_run
from tests.worker.test_workers import create_ready_task_with_context


class ApprovalClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(
            content=json.dumps(
                {
                    "decision": "approve",
                    "reason": "The requested path is narrow, in-repo, non-conflicting, and tied to deliverable evidence.",
                    "feedback": [],
                }
            ),
            exit_code=0,
            model="fake-team-lead",
        )


_review_path_expansion_request_async = review_path_expansion_request


def review_path_expansion_request(*args, **kwargs):
    return asyncio.run(_review_path_expansion_request_async(*args, **kwargs))


def test_worker_path_expansion_cli_show_and_list(conn, config, capsys):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    conn.execute("UPDATE tasks SET owned_paths = ? WHERE id = ?", (json.dumps(["pkg/module.py"]), task_id))
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    expansion_id = create_path_expansion_request(
        conn,
        config,
        PathExpansionRequestCreate(
            task_id=task_id,
            worker_run_id=run_id,
            requested_paths=["pkg/helper.py"],
            reason="The implementation needs this helper because the assigned deliverable requires reusable behavior.",
            deliverable_ids=["D1"],
            evidence=["helper keeps pkg/module.py focused"],
        ),
    )
    review_path_expansion_request(conn, config, expansion_id, actor="team_lead", team_lead_client=ApprovalClient())
    conn.commit()
    parser = build_parser()

    show_args = parser.parse_args(["--root", str(config.root), "debug", "worker", "path-expansion", "show", expansion_id])
    show_args.func(show_args)
    shown = json.loads(capsys.readouterr().out)
    assert shown["id"] == expansion_id
    assert shown["status"] == "approved"

    list_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "worker",
            "path-expansion",
            "list",
            "--task-id",
            task_id,
            "--status",
            "approved",
        ]
    )
    list_args.func(list_args)
    listed = json.loads(capsys.readouterr().out)
    assert [item["id"] for item in listed] == [expansion_id]

    revoke_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "worker",
            "path-expansion",
            "revoke",
            expansion_id,
            "--reason",
            "scope no longer needed",
        ]
    )
    revoke_args.func(revoke_args)
    assert capsys.readouterr().out.strip() == f"{expansion_id} -> revoked"

    show_args.func(show_args)
    shown = json.loads(capsys.readouterr().out)
    assert shown["status"] == "revoked"
    assert shown["revocation_reason"] == "scope no longer needed"
