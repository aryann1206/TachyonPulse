"""
TachyonPulse: Zero-Overhead Production Async & Thread Profiler

A lightweight, self-hosted APM alternative built natively for modern Python 3.15+.
Leverages PEP 799 (Tachyon profiler) and PEP 831 (frame pointers) for near-zero
overhead production diagnostics.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("tachyonpulse")
except PackageNotFoundError:
    __version__ = "0.0.0-dev"

__all__ = ["__version__"]
