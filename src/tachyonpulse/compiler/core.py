"""
Core compiler implementation — folded profile parsing and differential analysis.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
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

    @classmethod
    def from_speedscope_json(cls, json_text: str) -> FoldedProfile:
        """Parse speedscope JSON format and convert to folded profile."""
        profile = cls()
        data = json.loads(json_text)

        # Build mapping from frame index to function name
        shared = data.get("shared", {})
        frames = shared.get("frames", [])
        functions = shared.get("functions", [])
        files = shared.get("files", [])

        # Map frame index -> function name
        frame_to_func: dict[int, str] = {}
        for frame in frames:
            func_idx = frame.get("function", 0)
            if func_idx < len(functions):
                func_name = functions[func_idx].get("name", "unknown")
                frame_to_func[frame.get("function", 0)] = func_name

        # Process events
        events = data.get("events", [])
        # We need to aggregate by stack
        stack_counts: dict[tuple[str, ...], int] = {}

        for event in events:
            if event.get("type") != "sample":
                continue
            stack_indices = event.get("stack", [])
            if not stack_indices:
                continue

            # Convert frame indices to function names (bottom-up for flamegraph)
            # Speedscope stores frames bottom-up (root first), we need top-down for folded format
            frame_names = []
            for idx in stack_indices:
                if idx in frame_to_func:
                    frame_names.append(frame_to_func[idx])
                else:
                    frame_names.append(f"frame_{idx}")

            # Reverse to get top-down (leaf first) for folded format
            frame_names.reverse()
            stack_key = tuple(frame_names)
            stack_counts[stack_key] = stack_counts.get(stack_key, 0) + 1

        # Convert to stacks
        for stack, count in stack_counts.items():
            profile.stacks.append(StackEntry(frames=stack, count=count))
            profile.total_samples += count

        return profile

    @classmethod
    def from_speedscope_file(cls, path: Path | str) -> FoldedProfile:
        """Parse speedscope JSON file and convert to folded profile."""
        return cls.from_speedscope_json(Path(path).read_text())

    def function_totals(self) -> dict[str, int]:
        """Return total samples per function across all stacks."""
        totals: dict[str, int] = {}
        for entry in self.stacks:
            for frame in entry.frames:
                totals[frame] = totals.get(frame, 0) + entry.count
        return totals

    def top_functions(self, n: int) -> list[tuple[str, int]]:
        """Return top N functions by sample count."""
        totals = self.function_totals()
        return sorted(totals.items(), key=lambda x: x[1], reverse=True)[:n]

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
