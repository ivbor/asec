from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote, urlencode

from asec.runtime.app import AppContext

from .routes import handle_api_request
from .types import ApiRequest


class LocalApiError(RuntimeError):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


@dataclass(frozen=True)
class LocalApiClient:
    app: AppContext

    def request(self, method: str, target: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        response = handle_api_request(
            self.app,
            ApiRequest(
                method=method,
                target=target,
                body=json.dumps(body or {}).encode("utf-8") if body is not None else b"",
            ),
        )
        if response.status >= 400:
            error = response.body["error"]
            raise LocalApiError(response.status, error["code"], error["message"])
        return response.body

    def health(self) -> dict[str, Any]:
        return self.request("GET", "/health")

    def openapi(self) -> dict[str, Any]:
        return self.request("GET", "/openapi.json")

    def parity(self) -> dict[str, Any]:
        return self.request("GET", "/api/parity")

    def init(self) -> dict[str, Any]:
        return self.request("POST", "/control-plane/init")

    def projects(self) -> dict[str, Any]:
        return self.request("GET", "/control-plane/projects")

    def create_project(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/control-plane/projects", body)

    def create_task(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/control-plane/tasks", body)

    def task(self, task_id: str, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target(f"/control-plane/tasks/{_path_arg(task_id)}", query))

    def transition_task(self, task_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/tasks/{_path_arg(task_id)}/transition", body)

    def replace_task_scope(self, task_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/tasks/{_path_arg(task_id)}/replace-scope", body)

    def requirements(self, project_id: str) -> dict[str, Any]:
        return self.request("GET", f"/control-plane/projects/{_path_arg(project_id)}/requirements")

    def update_requirements(self, project_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/projects/{_path_arg(project_id)}/requirements", body)

    def check_requirements(self, project_id: str) -> dict[str, Any]:
        return self.request("GET", f"/control-plane/projects/{_path_arg(project_id)}/requirements/check")

    def summarize_requirements(self, project_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/projects/{_path_arg(project_id)}/requirements/summarize", body or {})

    def approve_requirements(self, project_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/projects/{_path_arg(project_id)}/requirements/approve", body or {})

    def reject_requirements(self, project_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/projects/{_path_arg(project_id)}/requirements/reject", body or {})

    def requirements_history(self, project_id: str) -> dict[str, Any]:
        return self.request("GET", f"/control-plane/projects/{_path_arg(project_id)}/requirements/history")

    def status(self, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target("/control-plane/status", query))

    def queue(self, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target("/control-plane/queue", query))

    def evidence(self, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target("/control-plane/evidence", query))

    def graph(self, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target("/control-plane/graph", query))

    def benchmarks(self, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target("/control-plane/benchmarks", query))

    def async_jobs(self, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target("/control-plane/async-jobs", query))

    def retry_async_job(self, job_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/unblock/async-jobs/{_path_arg(job_id)}/retry", body or {})

    def abandon_async_job(self, job_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/unblock/async-jobs/{_path_arg(job_id)}/abandon", body)

    def recover_async_job(self, job_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/unblock/async-jobs/{_path_arg(job_id)}/recover", body)

    def tick(self, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("POST", "/control-plane/tick", body or {})

    def run(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/control-plane/run", body)

    def create_run(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/control-plane/runs", body)

    def get_run(self, run_id: str) -> dict[str, Any]:
        return self.request("GET", f"/control-plane/runs/{_path_arg(run_id)}")

    def execute_run(self, run_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/runs/{_path_arg(run_id)}/execute", body)

    def execute_queued_runs(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/control-plane/runs/execute-queued", body)

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/runs/{_path_arg(run_id)}/cancel")

    def architecture_packages(self, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target("/control-plane/architecture/packages", query))

    def latest_architecture_package(self, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target("/control-plane/architecture/packages/latest", query))

    def architecture_package(self, package_id: str) -> dict[str, Any]:
        return self.request("GET", f"/control-plane/architecture/packages/{_path_arg(package_id)}")

    def create_architecture_package(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/control-plane/architecture/packages", body)

    def approve_architecture_package(self, package_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/architecture/packages/{_path_arg(package_id)}/approve", body or {})

    def request_architecture_revision(self, package_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/architecture/packages/{_path_arg(package_id)}/request-revision", body or {})

    def approve_architecture_for_sprint(self, package_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/architecture/packages/{_path_arg(package_id)}/approve-for-sprint", body or {})

    def architecture_decisions(self, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target("/control-plane/architecture/decisions", query))

    def architecture_decision(self, decision_id: str) -> dict[str, Any]:
        return self.request("GET", f"/control-plane/architecture/decisions/{_path_arg(decision_id)}")

    def create_architecture_decision(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/control-plane/architecture/decisions", body)

    def update_architecture_decision_status(self, decision_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/architecture/decisions/{_path_arg(decision_id)}/status", body)

    def architecture_reviews(self, package_id: str) -> dict[str, Any]:
        return self.request("GET", f"/control-plane/architecture/packages/{_path_arg(package_id)}/reviews")

    def create_architecture_review(self, package_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/architecture/packages/{_path_arg(package_id)}/reviews", body)

    def architecture_boundaries(self, package_id: str) -> dict[str, Any]:
        return self.request("GET", f"/control-plane/architecture/packages/{_path_arg(package_id)}/boundaries")

    def create_architecture_boundary(self, package_id: str, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/architecture/packages/{_path_arg(package_id)}/boundaries", body)

    def architecture_revisions(self, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target("/control-plane/architecture/revisions", query))

    def architecture_revision(self, revision_id: str) -> dict[str, Any]:
        return self.request("GET", f"/control-plane/architecture/revisions/{_path_arg(revision_id)}")

    def create_architecture_revision(self, body: dict[str, Any]) -> dict[str, Any]:
        return self.request("POST", "/control-plane/architecture/revisions", body)

    def worker_team_inspection(self, team_id: str, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target(f"/control-plane/worker-teams/{_path_arg(team_id)}/inspect", query))

    def artifact(self, artifact_id: str, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target(f"/control-plane/artifacts/{_path_arg(artifact_id)}", query))

    def trace(self, event_id: str, **query: Any) -> dict[str, Any]:
        return self.request("GET", _target(f"/control-plane/traces/{_path_arg(event_id)}", query))

    def safe_decide_worker_run(self, worker_run_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/unblock/worker-runs/{_path_arg(worker_run_id)}/safe-decide", body or {})

    def apply_worker_team_review(self, worker_team_id: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.request("POST", f"/control-plane/unblock/worker-teams/{_path_arg(worker_team_id)}/apply-review", body or {})

    def debug_cli(self, argv: list[str]) -> dict[str, Any]:
        return self.request("POST", "/debug/cli", {"argv": argv})


def _target(path: str, query: dict[str, Any]) -> str:
    filtered = {key: value for key, value in query.items() if value is not None}
    if not filtered:
        return path
    return path + "?" + urlencode(filtered, doseq=True)


def _path_arg(value: str) -> str:
    return quote(value, safe="")
