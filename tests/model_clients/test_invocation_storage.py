from asec.model_clients.invocation_events import (
    MODEL_INVOCATION_COMPLETED_TOPIC,
    ModelInvocationStorageSubscriber,
    build_model_call_invocation_event,
    record_model_call_invocation,
)
from asec.monitoring.events import LocalEventBroker
from asec.model_clients.base import ModelResponse
from asec.model_clients.errors import ModelErrorClassification
from asec.model_clients.invocations import get_model_invocation_result
import json


def _model_error() -> ModelErrorClassification:
    return ModelErrorClassification(
        error_class="none",
        retryable=False,
        resolution_strategy="continue",
        reason="ok",
    )


def _fixture() -> dict:
    return {
        "id": "fixture-1",
        "description": "test fixture",
        "inputs": {"project_id": "missing-project"},
        "expected": {},
    }


def test_record_model_call_invocation_publishes_and_persists(conn, config):
    broker = LocalEventBroker()
    observed = []
    broker.subscribe(MODEL_INVOCATION_COMPLETED_TOPIC, observed.append)

    invocation_id = record_model_call_invocation(
        conn,
        config,
        test_name="pm",
        role="project_manager",
        run_name="test",
        fixture=_fixture(),
        system_prompt="system",
        fixture_prompt="fixture",
        response=ModelResponse(content="{}", exit_code=0, model="static"),
        model_error=_model_error(),
        broker=broker,
    )

    assert len(observed) == 1
    assert observed[0].topic == MODEL_INVOCATION_COMPLETED_TOPIC
    assert observed[0].payload["model_invocation_id"] == invocation_id
    row = get_model_invocation_result(conn, invocation_id)
    assert row["role"] == "project_manager"
    assert row["error_class"] == "none"
    assert json.loads(row["token_usage"]) == {
        "completion_tokens": 1,
        "prompt_tokens": 12,
        "total_tokens": 13,
    }
    assert json.loads(row["metadata"])["token_usage_source"] == "estimated"


def test_model_invocation_storage_subscriber_can_be_registered_directly(conn, config):
    broker = LocalEventBroker()
    subscriber = ModelInvocationStorageSubscriber(conn, config, actor="test")
    broker.subscribe(MODEL_INVOCATION_COMPLETED_TOPIC, subscriber.handle)
    event = build_model_call_invocation_event(
        conn,
        test_name="sprint_planning",
        role="sprint_planner",
        run_name="test",
        fixture=_fixture(),
        system_prompt="system",
        fixture_prompt="fixture",
        response=ModelResponse(content="{}", exit_code=0, model="static"),
        model_error=_model_error(),
    )

    broker.publish(event)

    assert subscriber.invocation_ids == [event.payload["model_invocation_id"]]
    row = get_model_invocation_result(conn, subscriber.invocation_ids[0])
    assert row["role"] == "sprint_planner"
    assert row["model"] == "static"


def test_build_model_call_invocation_event_keeps_missing_project_id_in_metadata_only(conn):
    event = build_model_call_invocation_event(
        conn,
        test_name="pm",
        role="project_manager",
        run_name="test",
        fixture=_fixture(),
        system_prompt="system",
        fixture_prompt="fixture",
        response=ModelResponse(content="{}", exit_code=0, model="static"),
        model_error=_model_error(),
    )

    assert event.payload["project_id"] is None
    assert event.payload["metadata"]["fixture_id"] == "fixture-1"
