"""
Core blocker detector implementation — event-loop blocking detection.

Uses sys.monitoring to track coroutine execution time and identify
coroutines that block the event loop longer than a threshold.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
import sys
from dataclasses import dataclass
from typing import TYPE_CHECKING, Optional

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
    and measure wall-clock execution time. Emits blocker events when
    a coroutine's blocked duration exceeds the configured threshold.
    """

    def __init__(self, threshold_ms: float = 20.0) -> None:
        self.threshold_ms = threshold_ms
        self._events: list[BlockerEvent] = []
        self._active_tasks: dict[int, tuple[int, str, str, int, int]] = (
            {}  # task_id -> (start_ns, coro_name, filename, lineno, depth)
        )
        self._lock = threading.Lock()
        self._tool_id: int | None = None
        self._monitoring = False

    # ------------------------------------------------------------------
    # Monitoring setup / teardown
    # ------------------------------------------------------------------

    def _get_tool_id(self) -> int:
        """Claim a sys.monitoring tool id."""
        if self._tool_id is None:
            # Claim a free tool id; PROFILER_ID is 2, but we need to use use_tool_id first
            self._tool_id = sys.monitoring.PROFILER_ID
            # use_tool_id expects (tool_id, name)
            try:
                sys.monitoring.use_tool_id(self._tool_id, "tachyonpulse-detect")
            except Exception:
                # fallback: try id 0
                self._tool_id = 0
                sys.monitoring.use_tool_id(self._tool_id, "tachyonpulse-detect")
        return self._tool_id

    def start_monitoring(self) -> None:
        """Enable sys.monitoring callbacks for blocker detection."""
        if self._monitoring:
            return
        tool_id = self._get_tool_id()
        self._tool_id = tool_id

        # Enable PY_START and PY_RESUME (and PY_RETURN for exit detection)
        events = (
            sys.monitoring.events.PY_START
            | sys.monitoring.events.PY_RESUME
            | sys.monitoring.events.PY_RETURN
        )
        # First set the tool as in use via use_tool_id (already done)
        sys.monitoring.set_events(tool_id, events)

        # Register per-event callbacks
        sys.monitoring.register_callback(tool_id, sys.monitoring.events.PY_START, self._on_py_start)
        sys.monitoring.register_callback(tool_id, sys.monitoring.events.PY_RESUME, self._on_py_resume)
        sys.monitoring.register_callback(tool_id, sys.monitoring.events.PY_RETURN, self._on_py_return)

        self._monitoring = True

    def stop_monitoring(self) -> None:
        """Disable sys.monitoring callbacks."""
        if not self._monitoring or self._tool_id is None:
            return
        tool_id = self._tool_id
        try:
            sys.monitoring.set_events(tool_id, sys.monitoring.events.NO_EVENTS)
        except Exception:
            pass
        self._monitoring = False
        self._tool_id = None
        # Reset state
        with self._lock:
            self._active_tasks.clear()
            self._events.clear()

    # ------------------------------------------------------------------
    # Callback implementations
    # ------------------------------------------------------------------

    def _get_coro_info(self) -> tuple[str, str, int] | None:
        """Extract coroutine name, file, and line from the current frame."""
        try:
            frame = sys._getframe(1)
            code = frame.f_code
            # Check if this is a coroutine/async function (CO_COROUTINE = 0x80)
            is_coro = bool(code.co_flags & 0x80)
            qualname = code.co_qualname if hasattr(code, "co_qualname") else code.co_name
            fname = code.co_filename
            lineno = code.co_firstlineno
            if is_coro or qualname in {"async", "await", "PY_START", "PY_RESUME", "PY_RETURN"}:
                # Filter out internal monitoring noise
                pass
            return qualname, fname, lineno
        except Exception:
            return None

    def _on_py_start(self, event: int, *args: object) -> None:
        """Called on PY_START — record coroutine entry."""
        # args may contain (code, instruction_offset) or similar; extract from frame
        info = self._get_coro_info()
        if info is None:
            return
        qualname, filename, lineno = info
        # Further filter: only track real async functions, not monitoring internals
        # Quick heuristic: skip names that are clearly not user coroutines
        skip_names = {
            "PY_START", "PY_RESUME", "PY_RETURN", "_on_py_start", "_on_py_resume", "_on_py_return",
            "run", "main", "callback", "monitoring",
        }
        if qualname in skip_names:
            return

        # Get current asyncio task id if possible
        task_id: int
        try:
            task = asyncio.current_task()
            task_id = id(task) if task else threading.get_ident()
        except RuntimeError:
            # No running event loop
            task_id = threading.get_ident()

        timestamp_ns = time.time_ns()
        with self._lock:
            # depth is number of currently active tasks (nesting)
            depth = len(self._active_tasks)
            self._active_tasks[task_id] = (timestamp_ns, qualname, filename, lineno, depth)

    def _on_py_resume(self, event: int, *args: object) -> None:
        """Called on PY_RESUME — can be used to update state, but primary timing uses PY_START/return."""
        # We primarily use PY_START/PY_RETURN for timing; PY_RESUME is tracked for completeness.
        pass

    def _on_py_return(self, event: int, *args: object) -> None:
        """Called on PY_RETURN — compute duration and emit blocker if exceeded."""
        # Determine qualname from the current frame
        try:
            frame = sys._getframe(1)
            code = frame.f_code
            qualname = code.co_qualname if hasattr(code, "co_qualname") else code.co_name
        except Exception:
            qualname = ""

        # Determine task_id: try current asyncio task
        task_id: int
        try:
            task = asyncio.current_task()
            task_id = id(task) if task else threading.get_ident()
        except RuntimeError:
            task_id = threading.get_ident()

        with self._lock:
            entry = self._active_tasks.pop(task_id, None)
            if entry is None:
                # Not tracked; ignore
                return

        start_ns, coroutine, filename, lineno, depth = entry
        duration_ns = time.time_ns() - start_ns
        duration_ms = duration_ns / 1_000_000

        if duration_ms >= self.threshold_ms:
            # Build async stack from currently active tasks (sorted by depth)
            with self._lock:
                active_sorted = sorted(self._active_tasks.values(), key=lambda x: x[4])
                async_stack = tuple(t[1] for t in active_sorted) + (coroutine,)

            event_obj = BlockerEvent(
                timestamp_ns=time.time_ns(),
                task_id=task_id,
                coroutine=coroutine,
                filename=filename,
                lineno=lineno,
                duration_ms=duration_ms,
                async_stack=async_stack,
            )
            with self._lock:
                self._events.append(event_obj)
        # If duration below threshold, we just discard (entry already popped)


    def get_events(self) -> list[BlockerEvent]:
        """Get all detected blocker events."""
        return list(self._events)
