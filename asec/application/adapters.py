from __future__ import annotations

from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
import json
import re
import uuid

from asec.application.services import AsecPorts
from asec.code_intelligence.context_assembly import assemble_task_context
from asec.control.approvals import create_approval, list_approvals
from asec.control.models import ApprovalCreate, TaskCreate
from asec.control.tasks import create_task
from asec.model_clients.base import ModelClient, ModelRequest
from asec.monitoring.artifacts import read_artifact, write_artifact
from asec.monitoring.audit import record_event
from asec.monitoring.storage.repositories.artifacts import get_artifact
from asec.ports import ApprovalDecision, LockHandle, TaskImplementationSpec, ToolExecutionRequest, ToolExecutionResult, WorkspaceHandle
from asec.ports.contracts import JsonObject, JsonValue
from asec.runtime.app import AppContext
from asec.runtime.config import Config
from asec.storage.types import DatabaseConnection
from asec.tools.locks import acquire_lock, release_lock
from asec.tools.tool_runner import run_tool_request

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SECRET_FIELD_MARKERS = (
    "access_key",
    "api_key",
    "auth_token",
    "password",
    "private_key",
    "refresh_token",
    "secret",
    "token",
)


def _json_row(row: object | None) -> JsonObject | None:
    if row is None:
        return None
    if hasattr(row, "keys"):
        return {str(key): _json_value(row[key]) for key in row.keys()}
    if isinstance(row, Mapping):
        return {str(key): _json_value(value) for key, value in row.items()}
    raise TypeError(f"cannot convert row to JSON object: {type(row).__name__}")


def _json_value(value: object) -> JsonValue:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, bytes):
        return value.decode("utf-8")
    if isinstance(value, Mapping):
        return {str(key): _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return str(value)


def _redacted_row(row: JsonObject) -> JsonObject:
    redacted = dict(row)
    for name in list(redacted):
        lowered = name.lower()
        if any(marker in lowered for marker in _SECRET_FIELD_MARKERS):
            redacted[name] = "[REDACTED]"
    return redacted


def _require_identifier(value: str) -> str:
    if not _IDENTIFIER.match(value):
        raise ValueError(f"unsafe SQL identifier: {value}")
    return value


@dataclass(frozen=True)
class RuntimeStateTransaction:
    conn: DatabaseConnection

    def commit(self) -> None:
        self.conn.commit()

    def rollback(self) -> None:
        self.conn.rollback()


@dataclass(frozen=True)
class RuntimeStateStore:
    """Generic id-based state adapter over an existing ASEC DB connection."""

    conn: DatabaseConnection

    @contextmanager
    def transaction(self) -> Iterator[RuntimeStateTransaction]:
        yield RuntimeStateTransaction(self.conn)

    def fetch_one(self, collection: str, key: str) -> JsonObject | None:
        table = _require_identifier(collection)
        row = self.conn.execute(f"SELECT * FROM {table} WHERE id = ?", (key,)).fetchone()
        return _json_row(row)

    def fetch_many(self, collection: str, *, filters: Mapping[str, JsonValue] | None = None) -> list[JsonObject]:
        table = _require_identifier(collection)
        clauses: list[str] = []
        params: list[JsonValue] = []
        for name, value in (filters or {}).items():
            clauses.append(f"{_require_identifier(name)} = ?")
            params.append(value)
        where = " WHERE " + " AND ".join(clauses) if clauses else ""
        rows = self.conn.execute(f"SELECT * FROM {table}{where}", tuple(params)).fetchall()
        return [row for row in (_json_row(item) for item in rows) if row is not None]

    def put(self, collection: str, key: str, value: Mapping[str, JsonValue]) -> None:
        table = _require_identifier(collection)
        payload = {str(name): item for name, item in value.items()}
        payload.setdefault("id", key)
        columns = [_require_identifier(name) for name in payload]
        placeholders = ", ".join("?" for _ in columns)
        assignments = ", ".join(f"{column} = excluded.{column}" for column in columns if column != "id")
        column_list = ", ".join(columns)
        query = f"INSERT INTO {table} ({column_list}) VALUES ({placeholders})"
        if assignments:
            query = f"{query} ON CONFLICT(id) DO UPDATE SET {assignments}"
        self.conn.execute(query, tuple(payload[column] for column in columns))


@dataclass(frozen=True)
class RuntimeArtifactStore:
    conn: DatabaseConnection
    config: Config
    created_by: str = "application"
    project_id: str | None = None
    task_id: str | None = None

    def read(self, artifact_id: str) -> bytes:
        artifact = get_artifact(self.conn, artifact_id)
        if artifact is None:
            raise ValueError(f"artifact not found: {artifact_id}")
        return read_artifact(self.config, artifact["content_ref"]).encode("utf-8")

    def write(self, *, kind: str, content: bytes, metadata: Mapping[str, JsonValue] | None = None) -> str:
        payload: str | dict[str, object] = content.decode("utf-8")
        if metadata:
            payload = {"content": payload, "metadata": dict(metadata)}
        return write_artifact(
            self.conn,
            self.config,
            kind,
            payload,
            created_by=self.created_by,
            project_id=self.project_id,
            task_id=self.task_id,
            suffix=".txt" if not metadata else ".json",
        )


@dataclass(frozen=True)
class RuntimeEventSink:
    conn: DatabaseConnection
    config: Config
    actor: str = "application"

    def emit(self, *, event_type: str, target_type: str, target_id: str, metadata: Mapping[str, JsonValue] | None = None) -> None:
        record_event(
            self.conn,
            self.config,
            actor=self.actor,
            event_type=event_type,
            target_type=target_type,
            target_id=target_id,
            metadata=dict(metadata or {}),
        )


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class UuidGenerator:
    def new_id(self, prefix: str | None = None) -> str:
        value = str(uuid.uuid4())
        return f"{prefix}-{value}" if prefix else value


@dataclass(frozen=True)
class RuntimeLockManager:
    conn: DatabaseConnection

    def try_acquire(self, name: str, *, owner: str, ttl_seconds: int | None = None) -> LockHandle | None:
        ttl = ttl_seconds if ttl_seconds is not None else 300
        if not acquire_lock(self.conn, name, owner, ttl_seconds=ttl):
            return None
        return LockHandle(name=name, token=owner, metadata={"ttl_seconds": ttl})

    def release(self, handle: LockHandle) -> None:
        release_lock(self.conn, handle.name, handle.token)


@dataclass(frozen=True)
class RuntimeWorkspaceProvider:
    config: Config

    def open(self, project_id: str, *, task_id: str | None = None, writable: bool = False) -> WorkspaceHandle:
        return WorkspaceHandle(
            root=self.config.root,
            metadata={"project_id": project_id, "task_id": task_id, "writable": writable},
        )


@dataclass(frozen=True)
class RuntimeContextIndexer:
    conn: DatabaseConnection
    config: Config
    actor: str = "application"

    def assemble(self, *, project_id: str, task_id: str, paths: tuple[str, ...] | list[str] = ()) -> JsonObject:
        payload = assemble_task_context(self.conn, self.config, task_id, actor=self.actor)
        payload["requested_project_id"] = project_id
        if paths:
            payload["requested_paths"] = list(paths)
        return _json_value(payload)

    def query(self, *, bundle_id: str, kind: str, query: str | None = None, limit: int = 50) -> JsonObject:
        artifact = get_artifact(self.conn, bundle_id)
        if artifact is None:
            raise ValueError(f"context bundle not found: {bundle_id}")
        payload = json.loads(read_artifact(self.config, artifact["content_ref"]))
        value = payload.get(kind) if isinstance(payload, dict) else None
        if isinstance(value, list):
            if query:
                needle = query.lower()
                value = [item for item in value if needle in json.dumps(item, sort_keys=True).lower()]
            value = value[:limit]
        return {"bundle_id": bundle_id, "kind": kind, "result": _json_value(value)}


@dataclass(frozen=True)
class ModelClientPortAdapter:
    client: ModelClient
    working_directory: str | None = None

    async def complete(
        self,
        *,
        role: str,
        prompt: str,
        system_prompt: str | None = None,
        metadata: Mapping[str, JsonValue] | None = None,
    ) -> JsonObject:
        metadata_dict = dict(metadata or {})
        model = metadata_dict.get("model")
        reasoning_effort = metadata_dict.get("reasoning_effort")
        response = await self.client.complete(
            ModelRequest(
                prompt=prompt,
                system_prompt=system_prompt,
                working_directory=self.working_directory,
                metadata={"role": role, **{str(key): str(value) for key, value in metadata_dict.items()}},
                model=model if isinstance(model, str) else None,
                reasoning_effort=reasoning_effort if isinstance(reasoning_effort, str) else None,
            )
        )
        return {
            "content": response.content,
            "exit_code": response.exit_code,
            "stderr": response.stderr,
            "model": response.model,
            "token_usage": response.token_usage or {},
            "duration_ms": response.duration_ms,
        }


class UnconfiguredModelPort:
    async def complete(self, *, role: str, prompt: str, system_prompt: str | None = None, metadata: Mapping[str, JsonValue] | None = None) -> JsonObject:
        raise RuntimeError("no model client configured for this ASEC application boundary")


class UnsupportedBundleCodec:
    def export_bundle(self, *, project_id: str, collections: tuple[str, ...] | list[str] = ()) -> bytes:
        raise RuntimeError("no bundle codec configured for this ASEC application boundary")

    def import_bundle(self, content: bytes, *, mode: str = "validate") -> JsonObject:
        raise RuntimeError("no bundle codec configured for this ASEC application boundary")


@dataclass(frozen=True)
class RuntimeBundleCodec:
    """Versioned JSON bundle codec for portable project-state inspection.

    Restore is intentionally conservative: plain restore inserts missing rows
    and accepts identical existing rows, while restore_overwrite is required to
    replace changed rows.
    """

    conn: DatabaseConnection
    default_collections: tuple[str, ...] = (
        "projects",
        "tasks",
        "tool_gap_proposals",
        "custom_tool_capabilities",
        "artifacts",
        "approvals",
        "audit_events",
    )

    def export_bundle(self, *, project_id: str, collections: tuple[str, ...] | list[str] = ()) -> bytes:
        selected = tuple(collections) if collections else self.default_collections
        payload = {
            "schema_version": 1,
            "project_id": project_id,
            "redaction": {
                "secret_fields": _SECRET_FIELD_MARKERS,
                "strategy": "column-name marker redaction",
            },
            "artifact_content": {
                "included": False,
                "policy": "database artifact rows are exported; artifact file bytes are not embedded",
            },
            "collections": {collection: self._export_collection(collection, project_id) for collection in selected},
        }
        return json.dumps(payload, sort_keys=True).encode("utf-8")

    def import_bundle(self, content: bytes, *, mode: str = "validate") -> JsonObject:
        if mode not in {"validate", "restore", "restore_overwrite"}:
            raise ValueError("portable bundle import mode must be validate, restore, or restore_overwrite")
        project_id, collections, counts = self._validated_bundle(content)
        conflicts = self._conflicts(collections)
        if mode == "restore" and conflicts:
            raise ValueError(f"portable bundle restore has conflicts; use restore_overwrite to replace changed rows: {json.dumps(conflicts, sort_keys=True)}")
        restored_rows = 0
        if mode in {"restore", "restore_overwrite"}:
            for name, rows in collections.items():
                for row in rows:
                    restored_rows += self._restore_row(name, project_id=project_id, row=row, overwrite=mode == "restore_overwrite")
            self._record_bundle_import_event(project_id=project_id, mode=mode, counts=counts, conflicts=conflicts, restored_rows=restored_rows)
        return {
            "ok": True,
            "mode": mode,
            "project_id": project_id,
            "collection_counts": counts,
            "conflicts": conflicts,
            "restored_rows": restored_rows,
        }

    def _export_collection(self, collection: str, project_id: str) -> list[JsonObject]:
        table = _require_identifier(collection)
        columns = _column_names(self.conn, table)
        if table == "projects":
            rows = self.conn.execute(f"SELECT * FROM {table} WHERE id = ?", (project_id,)).fetchall()
        elif "project_id" in columns:
            rows = self.conn.execute(f"SELECT * FROM {table} WHERE project_id = ?", (project_id,)).fetchall()
        else:
            raise ValueError(f"collection is not project-scoped: {collection}")
        return [_redacted_row(row) for row in (_json_row(item) for item in rows) if row is not None]

    def _validated_bundle(self, content: bytes) -> tuple[str, Mapping[str, list[Mapping[str, JsonValue]]], dict[str, JsonValue]]:
        payload = json.loads(content.decode("utf-8"))
        if not isinstance(payload, Mapping):
            raise ValueError("portable bundle must contain a JSON object")
        if payload.get("schema_version") != 1:
            raise ValueError("unsupported portable bundle schema_version")
        project_id = payload.get("project_id")
        if not isinstance(project_id, str) or not project_id.strip():
            raise ValueError("portable bundle is missing project_id")
        collections = payload.get("collections")
        if not isinstance(collections, Mapping):
            raise ValueError("portable bundle is missing collections")
        validated: dict[str, list[Mapping[str, JsonValue]]] = {}
        counts: dict[str, JsonValue] = {}
        for name, rows in collections.items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("portable bundle collection names must be strings")
            if not isinstance(rows, list):
                raise ValueError(f"portable bundle collection {name} must be a list")
            for row in rows:
                if not isinstance(row, Mapping):
                    raise ValueError(f"portable bundle collection {name} rows must be objects")
                self._validate_project_scoped_row(name, project_id=project_id, row=row)
            validated[name] = rows
            counts[name] = len(rows)
        return project_id, validated, counts

    def _validate_project_scoped_row(self, collection: str, *, project_id: str, row: Mapping[str, JsonValue]) -> None:
        table = _require_identifier(collection)
        columns = _column_names(self.conn, table)
        if "id" not in columns:
            raise ValueError(f"collection cannot be restored without id column: {collection}")
        row_id = row.get("id")
        if not isinstance(row_id, str) or not row_id.strip():
            raise ValueError(f"portable bundle row in {collection} is missing id")
        if table == "projects":
            if row_id != project_id:
                raise ValueError("portable bundle project row does not match bundle project_id")
            return
        if "project_id" not in columns:
            raise ValueError(f"collection is not project-scoped: {collection}")
        if row.get("project_id") != project_id:
            raise ValueError(f"portable bundle row in {collection} has mismatched project_id")

    def _conflicts(self, collections: Mapping[str, list[Mapping[str, JsonValue]]]) -> list[JsonObject]:
        conflicts: list[JsonObject] = []
        for name, rows in collections.items():
            table = _require_identifier(name)
            columns = _column_names(self.conn, table)
            for row in rows:
                row_id = row.get("id")
                if not isinstance(row_id, str):
                    continue
                existing = self.conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
                existing_json = _json_row(existing)
                if existing_json is None:
                    continue
                incoming = {key: value for key, value in row.items() if key in columns}
                comparable_existing = {key: existing_json.get(key) for key in incoming}
                if comparable_existing != incoming:
                    conflicts.append({"collection": table, "id": row_id})
        return conflicts

    def _restore_row(self, collection: str, *, project_id: str, row: Mapping[str, JsonValue], overwrite: bool) -> int:
        table = _require_identifier(collection)
        columns = _column_names(self.conn, table)
        self._validate_project_scoped_row(table, project_id=project_id, row=row)
        payload = {name: value for name, value in row.items() if name in columns}
        if not payload:
            return 0
        row_id = payload.get("id")
        existing = self.conn.execute(f"SELECT id FROM {table} WHERE id = ?", (row_id,)).fetchone() if isinstance(row_id, str) else None
        if existing is not None and not overwrite:
            return 0
        ordered_columns = list(payload)
        placeholders = ", ".join("?" for _ in ordered_columns)
        column_list = ", ".join(ordered_columns)
        assignments = ", ".join(f"{column} = excluded.{column}" for column in ordered_columns if column != "id")
        query = f"INSERT INTO {table} ({column_list}) VALUES ({placeholders})"
        if assignments:
            query = f"{query} ON CONFLICT(id) DO UPDATE SET {assignments}"
        self.conn.execute(query, tuple(payload[column] for column in ordered_columns))
        return 1

    def _record_bundle_import_event(
        self,
        *,
        project_id: str,
        mode: str,
        counts: Mapping[str, JsonValue],
        conflicts: list[JsonObject],
        restored_rows: int,
    ) -> None:
        try:
            columns = _column_names(self.conn, "audit_events")
        except Exception:
            return
        required = {"id", "actor", "event_type", "target_type", "target_id", "metadata", "created_at"}
        if not required.issubset(columns):
            return
        event_id = str(uuid.uuid4())
        metadata = {
            "mode": mode,
            "collection_counts": dict(counts),
            "conflicts": conflicts,
            "restored_rows": restored_rows,
            "artifact_content_included": False,
        }
        self.conn.execute(
            """
            INSERT INTO audit_events
                (id, actor, event_type, target_type, target_id, metadata, artifact_id, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                "bundle_import",
                "bundle.imported",
                "project",
                project_id,
                json.dumps(metadata, sort_keys=True),
                None,
                datetime.now(UTC).isoformat(),
            ),
        )


@dataclass(frozen=True)
class RuntimeToolRequestExecutor:
    conn: DatabaseConnection
    config: Config

    async def execute(self, request: ToolExecutionRequest) -> ToolExecutionResult:
        request_id = request.arguments.get("request_id")
        if not isinstance(request_id, str) or not request_id.strip():
            raise ValueError("RuntimeToolRequestExecutor requires arguments.request_id")
        timeout = request.arguments.get("timeout_seconds")
        result = await run_tool_request(
            self.conn,
            self.config,
            request_id,
            timeout=int(timeout) if isinstance(timeout, int) else 30,
        )
        return ToolExecutionResult(
            exit_code=result.exit_code,
            stdout=result.stdout,
            stderr=result.stderr,
            error_class=result.error_class or "none",
            metadata={"summary": result.summary, "duration_ms": result.duration_ms},
        )


@dataclass(frozen=True)
class RuntimeApprovalManager:
    conn: DatabaseConnection
    config: Config

    def record(self, approval: ApprovalDecision) -> JsonObject:
        approval_id = create_approval(
            self.conn,
            self.config,
            ApprovalCreate(
                target_type=approval.target_type,
                target_id=approval.target_id,
                decision=approval.decision,
                actor=approval.actor,
                project_id=approval.project_id,
                task_id=approval.task_id,
                reason=approval.reason,
                metadata=dict(approval.metadata),
            ),
        )
        rows = list_approvals(self.conn, target_type=approval.target_type, target_id=approval.target_id)
        row = next((item for item in rows if item["id"] == approval_id), None)
        return {"approval_id": approval_id, "artifact_id": row["artifact_id"] if row is not None else None}


@dataclass(frozen=True)
class RuntimeTaskManager:
    conn: DatabaseConnection
    config: Config

    def create_implementation_task(self, spec: TaskImplementationSpec, *, actor: str = "operator") -> str:
        task = TaskCreate(
            project_id=spec.project_id,
            title=spec.title,
            goal=spec.goal,
            owner_role=spec.owner_role,
            owned_paths=spec.owned_paths,
            acceptance_criteria=spec.acceptance_criteria,
            allowed_tools=spec.allowed_tools,
            required_capabilities=spec.required_capabilities,
            test_expectations=spec.test_expectations,
        )
        task_id = create_task(self.conn, self.config, task, actor=actor)
        record_event(
            self.conn,
            self.config,
            actor=actor,
            event_type="tool_gap.implementation_task_created",
            target_type="task",
            target_id=task_id,
            metadata={
                "project_id": spec.project_id,
                "source_artifact_id": spec.source_artifact_id,
                "tool_name": spec.metadata.get("tool_name"),
            },
        )
        return task_id


@dataclass(frozen=True)
class RuntimeCaseProjection:
    conn: DatabaseConnection
    config: Config

    def projection(self, task_id: str) -> dict[str, Any]:
        from asec.decision_graph import get_case_projection
        return get_case_projection(self.conn, self.config, task_id=task_id)

    def validate_choice(self, *, task_id: str, choice_id: str, reason: str = "") -> dict[str, Any]:
        from asec.decision_graph import validate_case_choice
        result = validate_case_choice(self.conn, self.config, task_id=task_id, choice_id=choice_id, reason=reason)
        return {
            "accepted": result.accepted,
            "choice": result.choice.value if result.choice is not None else None,
            "allowed_choices": [choice.value for choice in result.allowed_choices],
            "reason": result.reason,
        }

    def stop(self, *, task_id: str, reason: str, actor: str = "operator") -> dict[str, Any]:
        from asec.decision_graph import get_case_projection, record_case_stop
        artifact_id = record_case_stop(self.conn, self.config, task_id=task_id, reason=reason, actor=actor)
        return {
            "stop_artifact_id": artifact_id,
            "case": get_case_projection(self.conn, self.config, task_id=task_id),
        }

    async def execute_choice(
        self,
        *,
        task_id: str,
        choice_id: str,
        client: ModelClient | None = None,
        max_tool_rounds: int = 3,
    ) -> dict[str, Any]:
        from asec.decision_graph import execute_case_choice
        result = await execute_case_choice(
            self.conn,
            self.config,
            task_id=task_id,
            choice_id=choice_id,
            client=client,
            max_tool_rounds=max_tool_rounds,
        )
        return {
            "choice": result.choice.value,
            "worker_run_id": result.worker_run_id,
            "verification_artifact_id": result.verification_artifact_id,
            "request_artifact_id": result.request_artifact_id,
            "case": result.projection,
        }


def runtime_ports_from_context(
    app: AppContext,
    conn: DatabaseConnection,
    *,
    model_client: ModelClient | None = None,
    actor: str = "application",
) -> AsecPorts:
    model_port = (
        ModelClientPortAdapter(model_client, working_directory=str(app.config.root))
        if model_client is not None
        else UnconfiguredModelPort()
    )
    return AsecPorts(
        state=RuntimeStateStore(conn),
        artifacts=RuntimeArtifactStore(conn, app.config, created_by=actor),
        models=model_port,
        tools=RuntimeToolRequestExecutor(conn, app.config),
        workspaces=RuntimeWorkspaceProvider(app.config),
        context=RuntimeContextIndexer(conn, app.config, actor=actor),
        locks=RuntimeLockManager(conn),
        events=RuntimeEventSink(conn, app.config, actor=actor),
        clock=SystemClock(),
        ids=UuidGenerator(),
        approvals=RuntimeApprovalManager(conn, app.config),
        tasks=RuntimeTaskManager(conn, app.config),
        bundles=RuntimeBundleCodec(conn),
        cases=RuntimeCaseProjection(conn, app.config),
    )


def _column_names(conn: DatabaseConnection, table: str) -> set[str]:
    cursor = conn.execute(f"SELECT * FROM {table} WHERE 1 = 0")
    return {str(column[0]) for column in (cursor.description or [])}
