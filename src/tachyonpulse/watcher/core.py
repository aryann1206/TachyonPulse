"""
Core watcher implementation — health monitoring and auto-dump.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


@dataclass(slots=True, frozen=True)
class WatchConfig:
    """Configuration for process watching."""

    pid: int
    health_url: str
    timeout_sec: float = 5.0
    interval_sec: float = 10.0
    output_dir: Path = Path("./dumps")
    sample_duration_sec: float = 2.0
    sample_frequency_hz: int = 5000
    cooldown_sec: float = 60.0
    max_dumps: int = 10


@dataclass(slots=True, frozen=True)
class DumpResult:
    """Result of a triggered dump."""

    timestamp: str
    dump_path: Path
    trigger_reason: str
    samples_collected: int
    blockers_detected: int


class ProcessWatcher:
    """
    Monitors a target process health and triggers dumps on failure.
    """

    def __init__(self, config: WatchConfig) -> None:
        self.config = config
        self._running = False
        self._dump_count = 0

    def start(self) -> None:
        """Start watching the process."""
        self._running = True
        raise NotImplementedError("Watcher not yet implemented")

    def stop(self) -> None:
        """Stop watching."""
        self._running = False

    def trigger_dump(self, reason: str) -> DumpResult:
        """Manually trigger a dump."""
        raise NotImplementedError("Dump trigger not yet implemented")
