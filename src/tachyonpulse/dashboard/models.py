"""
Dashboard data models.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


@dataclass(slots=True)
class FrameNode:
    """A node in the flamegraph tree."""

    name: str
    value: int
    children: list[FrameNode] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        """Convert to dict for JSON serialization."""
        return {
            "name": self.name,
            "value": self.value,
            "children": [c.to_dict() for c in self.children],
            "metadata": self.metadata,
        }


@dataclass(slots=True)
class ProfileData:
    """Complete profile data for dashboard rendering."""

    root: FrameNode
    total_samples: int
    sample_rate_hz: int
    duration_sec: float
    timestamp: str
    metadata: dict = field(default_factory=dict)
