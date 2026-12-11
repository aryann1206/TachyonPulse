"""
Differential Flamegraph Compiler — aggregates and compares profiling snapshots.

Converts raw stack samples into folded stack format, computes differential
flamegraphs between two profiles (e.g., Commit A vs Commit B).
"""

from .cli import diff, parse
from .core import DiffResult, FlamegraphCompiler, FoldedProfile

__all__ = ["FlamegraphCompiler", "FoldedProfile", "DiffResult", "parse", "diff"]
