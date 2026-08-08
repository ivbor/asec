import pytest

from asec.monitoring.events import Event, LocalEventBroker


def test_local_event_broker_delivers_to_topic_subscribers():
    broker = LocalEventBroker()
    received = []
    broker.subscribe("model_invocation.completed", received.append)

    event = broker.publish(
        Event(
            topic="model_invocation.completed",
            payload={"role": "sprint_planner", "error_class": "none"},
        )
    )

    assert received == [event]
    assert event.id
    assert event.created_at


def test_local_event_broker_delivers_to_wildcard_subscribers():
    broker = LocalEventBroker()
    received = []
    broker.subscribe("*", received.append)

    event = broker.publish(Event(topic="model_invocation.completed", payload={"role": "pm"}))

    assert received == [event]


def test_local_event_broker_unsubscribe_stops_delivery():
    broker = LocalEventBroker()
    received = []
    subscription = broker.subscribe("model_invocation.completed", received.append)
    broker.unsubscribe(subscription)

    broker.publish(Event(topic="model_invocation.completed", payload={"role": "pm"}))

    assert received == []


def test_local_event_broker_ignores_unsubscribe_for_unknown_subscription():
    broker = LocalEventBroker()
    subscription = broker.subscribe("model_invocation.completed", lambda event: None)
    broker.unsubscribe(subscription)
    broker.unsubscribe(subscription)


def test_event_requires_topic_and_dict_payload():
    with pytest.raises(ValueError, match="topic"):
        Event(topic="", payload={}).validate()

    with pytest.raises(ValueError, match="payload"):
        Event(topic="model_invocation.completed", payload=[]).validate()


def test_event_requires_dict_metadata():
    event = Event(topic="model_invocation.completed", payload={}, metadata=[])

    with pytest.raises(ValueError, match="metadata"):
        event.validate()


def test_subscribe_requires_topic():
    broker = LocalEventBroker()

    with pytest.raises(ValueError, match="topic"):
        broker.subscribe("", lambda event: None)


def test_publish_uses_snapshot_of_subscribers():
    broker = LocalEventBroker()
    received = []

    def first(event):
        received.append("first")
        broker.subscribe("model_invocation.completed", lambda next_event: received.append("late"))

    broker.subscribe("model_invocation.completed", first)
    broker.publish(Event(topic="model_invocation.completed", payload={}))

    assert received == ["first"]

    broker.publish(Event(topic="model_invocation.completed", payload={}))

    assert received == ["first", "first", "late"]
