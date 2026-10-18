from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from asec.code_intelligence.storage.repositories import code_intelligence as code_intelligence_repo
from asec.model_clients.base import ModelClient, ModelRequest
from asec.model_clients.errors import classify_model_response
from asec.model_clients.invocations import create_model_invocation_result
from asec.model_clients.models import ModelInvocationResultCreate
from asec.model_clients.runtime_ledger import complete_model_with_runtime_ledger
from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event
from asec.runtime.config import Config
from asec.tracing import TraceContext


def persist_symbols(
    conn: DatabaseConnection,
    code_file_id: str,
    path: str,
    language: str,
    symbols: list[Any],
    source_hash: str,
    timestamp: str,
) -> None:
    parent_ids: dict[str, str] = {}
    pending = list(symbols)
    while pending:
        symbol = pending.pop(0)
        parent_symbol_id = parent_ids.get(symbol.parent_qualified_name) if symbol.parent_qualified_name else None
        if symbol.parent_qualified_name and parent_symbol_id is None:
            pending.append(symbol)
            if all(item.parent_qualified_name != symbol.parent_qualified_name for item in pending):
                symbol_id = _insert_symbol(conn, code_file_id, path, language, symbol, None, source_hash, timestamp)
                parent_ids[symbol.qualified_name] = symbol_id
            continue
        symbol_id = _insert_symbol(conn, code_file_id, path, language, symbol, parent_symbol_id, source_hash, timestamp)
        parent_ids[symbol.qualified_name] = symbol_id


async def generate_model_symbol_descriptions(
    conn: DatabaseConnection,
    config: Config,
    codebase_map_id: str,
    *,
    candidate_symbol_ids: list[str],
    model_client: ModelClient,
    actor: str = "code_intelligence",
) -> dict[str, Any]:
    codebase_map = _require_codebase_map(conn, codebase_map_id)
    timestamp = now()
    prompt_definition_id = _ensure_symbol_description_prompt_definition(conn)
    generated: list[str] = []
    skipped_cached: list[str] = []
    failed: list[dict[str, str]] = []
    for symbol in _candidate_symbols(conn, codebase_map_id, candidate_symbol_ids):
        source_hash = symbol["content_hash"]
        cached = code_intelligence_repo.get_symbol_description_by_symbol_hash_type(
            conn,
            code_symbol_id=symbol["id"],
            source_hash=source_hash,
            source_type="model",
        )
        if cached is not None:
            skipped_cached.append(symbol["id"])
            continue
        prompt = _symbol_description_prompt(symbol)
        invocation_id = str(uuid.uuid4())
        trace_context = TraceContext(project_id=codebase_map["project_id"]).with_model_invocation(invocation_id)
        request = ModelRequest(
            prompt=prompt,
            working_directory=str(Path(codebase_map["repo_path"]).resolve()),
            metadata={
                "codebase_map_id": codebase_map_id,
                "symbol_id": symbol["id"],
                "symbol": symbol["qualified_name"],
            },
        )
        response = await complete_model_with_runtime_ledger(
            conn,
            config,
            model_client,
            request,
            context=trace_context,
            actor=actor,
            role="code_intelligence_symbol_description",
            operation="symbol_description_generation",
            source="model.code_intelligence",
            fallback_model="code-intelligence-client",
            metadata={
                "codebase_map_id": codebase_map_id,
                "symbol_id": symbol["id"],
                "symbol": symbol["qualified_name"],
                "path": symbol["path"],
            },
        )
        classification = classify_model_response(response)
        create_model_invocation_result(
            conn,
            config,
            ModelInvocationResultCreate(
                role="code_intelligence_symbol_description",
                prompt_definition_id=prompt_definition_id,
                model=response.model,
                exit_code=response.exit_code,
                error_class=classification.error_class,
                retryable=classification.retryable,
                resolution_strategy=classification.resolution_strategy,
                prompt=prompt,
                output=response.content,
                stderr=response.stderr,
                token_usage=response.token_usage,
                duration_ms=response.duration_ms,
                project_id=codebase_map["project_id"],
                metadata={
                    "codebase_map_id": codebase_map_id,
                    "symbol_id": symbol["id"],
                    "symbol": symbol["qualified_name"],
                    "path": symbol["path"],
                    "reason": classification.reason,
                },
            ),
            actor=actor,
            trace_context=trace_context,
            invocation_id=invocation_id,
        )
        if classification.error_class != "none":
            failed.append(
                {
                    "symbol_id": symbol["id"],
                    "qualified_name": symbol["qualified_name"],
                    "error_class": classification.error_class,
                    "resolution_strategy": classification.resolution_strategy,
                    "invocation_id": invocation_id,
                }
            )
            continue
        code_intelligence_repo.insert_symbol_description(
            conn,
            description_id=str(uuid.uuid4()),
            code_symbol_id=symbol["id"],
            source_hash=source_hash,
            description=response.content.strip(),
            source_type="model",
            source_quality="generated",
            metadata_json=json.dumps(
                {
                    "invocation_id": invocation_id,
                    "model": response.model or "",
                    "prompt_definition_id": prompt_definition_id,
                },
                sort_keys=True,
            ),
            generated_at=timestamp,
        )
        generated.append(symbol["id"])
    record_event(
        conn,
        config,
        actor=actor,
        event_type="symbol_descriptions.generated",
        target_type="codebase_map",
        target_id=codebase_map_id,
        metadata={
            "project_id": codebase_map["project_id"],
            "candidate_count": len(candidate_symbol_ids),
            "generated_count": len(generated),
            "skipped_cached_count": len(skipped_cached),
            "failed_count": len(failed),
        },
    )
    return {
        "codebase_map_id": codebase_map_id,
        "generated_symbol_ids": generated,
        "skipped_cached_symbol_ids": skipped_cached,
        "failed": failed,
    }


def _insert_symbol(
    conn: DatabaseConnection,
    code_file_id: str,
    path: str,
    language: str,
    symbol: Any,
    parent_symbol_id: str | None,
    source_hash: str,
    timestamp: str,
) -> str:
    symbol_id = str(uuid.uuid4())
    code_intelligence_repo.insert_code_symbol(
        conn,
        symbol_id=symbol_id,
        code_file_id=code_file_id,
        path=path,
        language=language,
        symbol_type=symbol.symbol_type,
        name=symbol.name,
        qualified_name=symbol.qualified_name,
        signature=symbol.signature,
        parent_symbol_id=parent_symbol_id,
        line_start=symbol.line_start,
        line_end=symbol.line_end,
        visibility=symbol.visibility,
        created_at=timestamp,
    )
    _insert_symbol_descriptions(conn, symbol_id, symbol, source_hash, timestamp)
    return symbol_id


def _insert_symbol_descriptions(
    conn: DatabaseConnection,
    symbol_id: str,
    symbol: Any,
    source_hash: str,
    timestamp: str,
) -> None:
    for description in getattr(symbol, "descriptions", []):
        code_intelligence_repo.insert_symbol_description(
            conn,
            description_id=str(uuid.uuid4()),
            code_symbol_id=symbol_id,
            source_hash=source_hash,
            description=description.description,
            source_type=description.source_type,
            source_quality=description.source_quality,
            metadata_json=json.dumps(description.metadata, sort_keys=True),
            generated_at=timestamp,
        )


def _require_codebase_map(conn: DatabaseConnection, codebase_map_id: str) -> sqlite3.Row:
    row = code_intelligence_repo.get_codebase_map(conn, codebase_map_id)
    if row is None:
        raise ValueError(f"codebase map not found: {codebase_map_id}")
    return row


def _candidate_symbols(
    conn: DatabaseConnection,
    codebase_map_id: str,
    candidate_symbol_ids: list[str],
) -> list[sqlite3.Row]:
    if not candidate_symbol_ids:
        return []
    rows = code_intelligence_repo.list_candidate_symbols(
        conn,
        codebase_map_id=codebase_map_id,
        candidate_symbol_ids=candidate_symbol_ids,
    )
    found_ids = {row["id"] for row in rows}
    missing = [symbol_id for symbol_id in candidate_symbol_ids if symbol_id not in found_ids]
    if missing:
        raise ValueError(f"candidate symbols not found in codebase map: {', '.join(missing)}")
    return rows


def _symbol_description_prompt(symbol: sqlite3.Row) -> str:
    return "\n".join(
        [
            "Write one concise technical description for this code symbol.",
            "Use only the provided metadata. Do not invent behavior.",
            "Return plain text, one sentence if possible.",
            "",
            f"Path: {symbol['path']}",
            f"Language: {symbol['language']}",
            f"Symbol type: {symbol['symbol_type']}",
            f"Qualified name: {symbol['qualified_name']}",
            f"Signature: {symbol['signature'] or ''}",
            f"Visibility: {symbol['visibility'] or ''}",
            f"Line span: {symbol['line_start'] or ''}-{symbol['line_end'] or ''}",
        ]
    )


def _ensure_symbol_description_prompt_definition(conn: DatabaseConnection) -> str:
    source_path = "builtin:code-symbol-description"
    version = "current"
    existing = code_intelligence_repo.get_prompt_definition(conn, source_path=source_path, version=version)
    if existing is not None:
        return existing["id"]
    prompt_id = str(uuid.uuid4())
    code_intelligence_repo.insert_prompt_definition(
        conn,
        prompt_id=prompt_id,
        role="code_intelligence_symbol_description",
        source_path=source_path,
        version=version,
        status="draft",
        input_schema_ref=None,
        output_schema_ref=None,
        notes="Built-in prompt for lazy candidate symbol description generation.",
        created_at=now(),
    )
    return prompt_id
