import asyncio
from collections import deque
from dataclasses import dataclass
import json
from threading import Lock
from typing import Any

from fastapi import Request


@dataclass(frozen=True)
class StreamEvent:
    seq: int
    event_type: str
    payload: dict[str, Any]


class EventBus:
    def __init__(self, max_events: int = 1000) -> None:
        self._events: deque[StreamEvent] = deque(maxlen=max_events)
        self._seq = 0
        self._lock = Lock()

    def publish(self, event_type: str, payload: dict[str, Any] | None = None) -> int:
        with self._lock:
            self._seq += 1
            seq = self._seq
            self._events.append(
                StreamEvent(
                    seq=seq,
                    event_type=event_type,
                    payload=payload or {},
                )
            )
            return seq

    def get_since(self, after_seq: int) -> list[StreamEvent]:
        with self._lock:
            return [event for event in self._events if event.seq > after_seq]


bus = EventBus()


def _to_sse(event: StreamEvent) -> str:
    body = json.dumps(
        {
            "type": event.event_type,
            "payload": event.payload,
            "seq": event.seq,
        }
    )
    return f"id: {event.seq}\nevent: update\ndata: {body}\n\n"


async def stream_events(request: Request, since: int = 0):
    last_seq = since

    while True:
        if await request.is_disconnected():
            break

        events = bus.get_since(last_seq)
        if events:
            for event in events:
                last_seq = event.seq
                yield _to_sse(event)
        else:
            yield ": keepalive\n\n"

        await asyncio.sleep(0.75)
