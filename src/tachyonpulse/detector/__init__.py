"""
Event-Loop Blocker Detector — identifies coroutines blocking the asyncio event loop.

Uses sys.monitoring to track coroutine execution time and detect blockers
exceeding a configurable threshold (default 20ms).
"""

from .cli import detect
from .core import BlockerDetector, BlockerEvent

__all__ = ["BlockerDetector", "BlockerEvent", "detect"]
