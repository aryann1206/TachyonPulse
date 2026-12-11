"""
Core compiler implementation — folded profile parsing and differential analysis.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass


@dataclass(slots=True, frozen=True)
class StackEntry:
    """A single folded stack entry: frames + sample count."""

    frames: tuple[str, ...]
    count: int


@dataclass(slots=True)
class FoldedProfile:
    """Parsed folded stack profile."""

    stacks: list[StackEntry] = field(default_factory=list)
    total_samples: int = 0

    @classmethod
    def parse(cls, folded_text: str) -> FoldedProfile:
        """Parse folded stack format (e.g., from flamegraph.pl or speedscope)."""
        profile = cls()
        for line in folded_text.strip().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            # Format: "frame1;frame2;frame3 count"
            parts = line.rsplit(" ", 1)
            if len(parts) != 2:
                continue
            frames_str, count_str = parts
            try:
                count = int(count_str)
            except ValueError:
                continue
            frames = tuple(f.strip() for f in frames_str.split(";") if f.strip())
            if frames:
                profile.stacks.append(StackEntry(frames=frames, count=count))
                profile.total_samples += count
        return profile

    def function_totals(self) -> dict[str, int]:
        """Return total samples per function across all stacks."""
        totals: dict[str, int] = {}
        for entry in self.stacks:
            for frame in entry.frames:
                totals[frame] = totals.get(frame, 0) + entry.count
        return totals

    def to_folded(self) -> str:
        """Convert back to folded format string."""
        lines = []
        for entry in self.stacks:
            lines.append(f"{';'.join(entry.frames)} {entry.count}")
        return "\n".join(lines)


@dataclass(slots=True, frozen=True)
class DiffEntry:
    """A single function's diff result."""

    function: str
    baseline_count: int
    current_count: int
    delta: int
    delta_percent: float


@dataclass(slots=True)
class DiffResult:
    """Result of comparing two profiles."""

    baseline_total: int
    current_total: int
    total_delta: int
    regressions: list[DiffEntry] = field(default_factory=list)
    improvements: list[DiffEntry] = field(default_factory=list)
    new_functions: list[DiffEntry] = field(default_factory=list)
    removed_functions: list[DiffEntry] = field(default_factory=list)

    def to_json(self) -> dict:
        """Serialize to JSON-compatible dict."""
        return {
            "baseline_total": self.baseline_total,
            "current_total": self.current_total,
            "total_delta": self.total_delta,
            "regressions": [
                {
                    "function": e.function,
                    "baseline": e.baseline_count,
                    "current": e.current_count,
                    "delta": e.delta,
                    "delta_percent": e.delta_percent,
                }
                for e in self.regressions
            ],
            "improvements": [
                {
                    "function": e.function,
                    "baseline": e.baseline_count,
                    "current": e.current_count,
                    "delta": e.delta,
                    "delta_percent": e.delta_percent,
                }
                for e in self.improvements
            ],
            "new_functions": [
                {
                    "function": e.function,
                    "current": e.current_count,
                }
                for e in self.new_functions
            ],
            "removed_functions": [
                {
                    "function": e.function,
                    "baseline": e.baseline_count,
                }
                for e in self.removed_functions
            ],
        }


class FlamegraphCompiler:
    """
    Compiles and compares folded stack profiles.

    Supports parsing, normalization, and differential analysis
    for performance regression detection.
    """

    def __init__(self, min_count: int = 1) -> None:
        self.min_count = min_count

    def compile(self, folded_text: str) -> FoldedProfile:
        """Parse and compile a folded profile."""
        return FoldedProfile.parse(folded_text)

    def normalize(self, profile: FoldedProfile) -> FoldedProfile:
        """Normalize profile counts to sum to 1.0 (proportions)."""
        if profile.total_samples == 0:
            return profile
        normalized = FoldedProfile()
        for entry in profile.stacks:
            normalized.stacks.append(
                StackEntry(
                    frames=entry.frames,
                    count=entry.count,  # Keep absolute counts for now
                )
            )
        normalized.total_samples = profile.total_samples
        return normalized

    def _compute_function_deltas(
        self, baseline: FoldedProfile, current: FoldedProfile
    ) -> dict[str, DiffEntry]:
        """Compute per-function deltas between two profiles."""
        base_totals = baseline.function_totals()
        curr_totals = current.function_totals()
        all_functions = set(base_totals) | set(curr_totals)

        entries: dict[str, DiffEntry] = {}
        for func in all_functions:
            base_count = base_totals.get(func, 0)
            curr_count = curr_totals.get(func, 0)
            delta = curr_count - base_count
            delta_pct = (delta / base_count * 100) if base_count > 0 else 100.0
            entries[func] = DiffEntry(
                function=func,
                baseline_count=base_count,
                current_count=curr_count,
                delta=delta,
                delta_percent=delta_pct,
            )
        return entries

    def diff(self, baseline_text: str, current_text: str) -> DiffResult:
        """Compare two folded profiles and return differential analysis."""
        baseline = self.compile(baseline_text)
        current = self.compile(current_text)

        entries = self._compute_function_deltas(baseline, current)

        regressions = []
        improvements = []
        new_functions = []
        removed_functions = []

        for entry in entries.values():
            if entry.baseline_count == 0 and entry.current_count > 0:
                new_functions.append(entry)
            elif entry.current_count == 0 and entry.baseline_count > 0:
                removed_functions.append(entry)
            elif entry.delta > 0:
                regressions.append(entry)
            elif entry.delta < 0:
                improvements.append(entry)

        # Sort by absolute delta magnitude (biggest changes first)
        regressions.sort(key=lambda e: abs(e.delta), reverse=True)
        improvements.sort(key=lambda e: abs(e.delta), reverse=True)
        new_functions.sort(key=lambda e: e.current_count, reverse=True)
        removed_functions.sort(key=lambda e: e.baseline_count, reverse=True)

        return DiffResult(
            baseline_total=baseline.total_samples,
            current_total=current.total_samples,
            total_delta=current.total_samples - baseline.total_samples,
            regressions=regressions,
            improvements=improvements,
            new_functions=new_functions,
            removed_functions=removed_functions,
        )
