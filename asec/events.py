from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

from .artifacts import now


EventHandler = Callable[["Event"], None]


@dataclass(frozen=True)
class Event:
    topic: str
    payload: dict[str, Any]
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: str = field(default_factory=now)
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "Event":
        if not self.topic or not self.topic.strip():
            raise ValueError("topic is required")
        if not isinstance(self.payload, dict):
            raise ValueError("payload must be a dict")
        if not isinstance(self.metadata, dict):
            raise ValueError("metadata must be a dict")
        return self


@dataclass(frozen=True)
class Subscription:
    id: str
    topic: str


class LocalEventBroker:
    def __init__(self) -> None:
        self._subscribers: dict[str, dict[str, EventHandler]] = {}

    def subscribe(self, topic: str, handler: EventHandler) -> Subscription:
        if not topic or not topic.strip():
            raise ValueError("topic is required")
        subscription = Subscription(id=str(uuid.uuid4()), topic=topic)
        self._subscribers.setdefault(topic, {})[subscription.id] = handler
        return subscription

    def unsubscribe(self, subscription: Subscription) -> None:
        topic_subscribers = self._subscribers.get(subscription.topic)
        if topic_subscribers is None:
            return
        topic_subscribers.pop(subscription.id, None)
        if not topic_subscribers:
            self._subscribers.pop(subscription.topic, None)

    def publish(self, event: Event) -> Event:
        event.validate()
        for handler in list(self._subscribers.get(event.topic, {}).values()):
            handler(event)
        for handler in list(self._subscribers.get("*", {}).values()):
            handler(event)
        return event
