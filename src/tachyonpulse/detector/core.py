"""
Core blocker detector implementation — event-loop blocking detection.

Uses sys.monitoring to track coroutine execution time and identify
coroutines that block the event loop longer than a threshold.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


@dataclass(slots=True, frozen=True)
class BlockerEvent:
    """A detected event-loop blocking event."""

    timestamp_ns: int
    task_id: int
    coroutine: str
    filename: str
    lineno: int
    duration_ms: float
    async_stack: tuple[str, ...]

    def to_json(self) -> dict:
        """Convert to JSON-serializable dict."""
        return {
            "timestamp_ns": self.timestamp_ns,
            "task_id": self.task_id,
            "coroutine": self.coroutine,
            "filename": self.filename,
            "lineno": self.lineno,
            "duration_ms": self.duration_ms,
            "async_stack": list(self.async_stack),
        }


class BlockerDetector:
    """
    Detects coroutines that block the asyncio event loop.

    Uses sys.monitoring callbacks to track coroutine entry/exit
    and measure wall-clock execution time.
    """

    def __init__(self, threshold_ms: float = 20.0) -> None:
        self.threshold_ms = threshold_ms
        self._events: list[BlockerEvent] = []
        self._active_tasks: dict[int, tuple[int, str, str, int, int]] = (
            {}  # task_id -> (start_ns, coro_name, filename, lineno, depth)
        )

    def record_entry(
        self,
        task_id: int,
        coroutine: str,
        filename: str,
        lineno: int,
        timestamp_ns: int,
    ) -> None:
        """Record coroutine entry (called on PY_AWAIT/PY_RESUME)."""
        # Track nesting depth for async stack reconstruction
        depth = len(self._active_tasks)
        self._active_tasks[task_id] = (timestamp_ns, coroutine, filename, lineno, depth)

    def record_exit(self, task_id: int, timestamp_ns: int) -> BlockerEvent | None:
        """Record coroutine exit and check for blocking (called on PY_YIELD/PY_AWAIT)."""
        if task_id not in self._active_tasks:
            return None

        start_ns, coroutine, filename, lineno, depth = self._active_tasks.pop(task_id)
        duration_ns = timestamp_ns - start_ns
        duration_ms = duration_ns / 1_000_000

        if duration_ms >= self.threshold_ms:
            # Build async stack from active tasks (simplified)
            async_stack = tuple(
                t[1]
                for t in sorted(self._active_tasks.values(), key=lambda x: x[4])
            ) + (coroutine,)

            event = BlockerEvent(
                timestamp_ns=timestamp_ns,
                task_id=task_id,
                coroutine=coroutine,
                filename=filename,
                lineno=lineno,
                duration_ms=duration_ms,
                async_stack=async_stack,
            )
            self._events.append(event)
            return event

        return None

    def get_events(self) -> list[BlockerEvent]:
        """Get all detected blocker events."""
        return list(self._events)

    def clear(self) -> None:
        """Clear all recorded events."""
        self._events.clear()
        self._active_tasks.clear()

    def to_jsonl(self) -> str:
        """Export events as JSON Lines."""
        import json

        return "\n".join(json.dumps(event.to_json()) for event in self._events)
