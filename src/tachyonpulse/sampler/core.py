"""
Core sampler implementation — PID attachment and statistical sampling.

This module will implement the Tachyon profiler integration for Python 3.15+.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


@dataclass(slots=True, frozen=True)
class StackFrame:
    """A single frame in a captured stack trace."""

    function: str
    filename: str
    lineno: int
    is_native: bool = False
    module: str | None = None


@dataclass(slots=True, frozen=True)
class Sample:
    """A single statistical profile sample."""

    thread_id: int
    timestamp_ns: int
    frames: tuple[StackFrame, ...]
    async_task_id: int | None = None
    async_stack: tuple[StackFrame, ...] = field(default_factory=tuple)


class Sampler:
    """
    External sampler that attaches to a running Python process.

    Uses Python 3.15's Tachyon profiler (PEP 799) for near-zero overhead
    statistical sampling of both OS threads and asyncio tasks.
    """

    def __init__(
        self,
        pid: int,
        frequency_hz: int = 1000,
        async_aware: bool = False,
        duration_sec: float | None = None,
    ) -> None:
        self.pid = pid
        self.frequency_hz = frequency_hz
        self.async_aware = async_aware
        self.duration_sec = duration_sec
        self._samples: list[Sample] = []
        self._running = False

    def start(self) -> None:
        """Start sampling the target process."""
        self._running = True
        # TODO: Implement actual Tachyon profiler attachment
        raise NotImplementedError("Tachyon profiler integration not yet implemented")

    def stop(self) -> list[Sample]:
        """Stop sampling and return collected samples."""
        self._running = False
        return self._samples

    def __enter__(self) -> Sampler:
        self.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.stop()
