"""
Live APM Dashboard — React + D3 flamegraph visualization with WebSocket streaming.

Provides real-time flamegraph updates, blocker alerts, search/filter,
and exportable HTML performance reports.
"""

from .models import FrameNode, ProfileData
from .server import serve

__all__ = ["serve", "ProfileData", "FrameNode"]
