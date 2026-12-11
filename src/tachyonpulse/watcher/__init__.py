"""
Hung-Process Watcher — automated snapshot triggers on health check failures.

Monitors target service health endpoints and captures full thread/coroutine
dumps when timeouts or errors are detected.
"""

from .cli import watch
from .core import DumpResult, ProcessWatcher, WatchConfig

__all__ = ["ProcessWatcher", "WatchConfig", "DumpResult", "watch"]
