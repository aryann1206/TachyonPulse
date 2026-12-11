"""
Post-Mortem Analyzer — analyzes hung-process dumps for root cause identification.

Provides CLI and TUI interfaces to inspect dump files, correlate blocker events,
and generate shareable HTML reports.
"""

from .cli import analyze
from .core import AnalysisReport, DumpAnalyzer

__all__ = ["DumpAnalyzer", "AnalysisReport", "analyze"]
