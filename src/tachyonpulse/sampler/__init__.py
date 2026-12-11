"""
External Sampler Engine — PID attachment and statistical sampling.

Uses Python 3.15's Tachyon profiler (PEP 799) and frame pointers (PEP 831)
to attach to running Python processes and capture stack traces with near-zero overhead.
"""

from .cli import attach
from .core import Sample, Sampler, StackFrame

__all__ = ["Sampler", "Sample", "StackFrame", "attach"]
