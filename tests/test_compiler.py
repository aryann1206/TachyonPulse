"""
Tests for the compiler module (flamegraph parsing and diffing).
"""

import json
from pathlib import Path

from tachyonpulse.compiler.core import FlamegraphCompiler, FoldedProfile


class TestFoldedProfile:
    """Tests for FoldedProfile parsing and manipulation."""

    def test_parse_simple(self, sample_folded_profile: str) -> None:
        profile = FoldedProfile.parse(sample_folded_profile)
        assert profile.total_samples == 250
        assert len(profile.stacks) == 4

    def test_parse_complex(self, complex_folded_profile: str) -> None:
        profile = FoldedProfile.parse(complex_folded_profile)
        assert profile.total_samples == 850
        assert len(profile.stacks) == 7

    def test_get_function_totals(self, sample_folded_profile: str) -> None:
        profile = FoldedProfile.parse(sample_folded_profile)
        totals = profile.function_totals()
        assert totals["func_a"] == 150
        assert totals["func_b"] == 150
        assert totals["func_c"] == 100
        assert totals["func_d"] == 50
        assert totals["func_x"] == 100
        assert totals["func_y"] == 75
        assert totals["func_z"] == 25


class TestFlamegraphCompiler:
    """Tests for FlamegraphCompiler."""

    def test_compile_basic(self, sample_folded_profile: str) -> None:
        compiler = FlamegraphCompiler()
        result = compiler.compile(sample_folded_profile)
        assert result.total_samples == 250
        assert len(result.stacks) == 4

    def test_normalize(self, sample_folded_profile: str) -> None:
        compiler = FlamegraphCompiler()
        profile = FoldedProfile.parse(sample_folded_profile)
        normalized = compiler.normalize(profile)
        # Normalized profile should have same total_samples
        assert normalized.total_samples == profile.total_samples


class TestDiffResult:
    """Tests for differential flamegraph comparison."""

    def test_diff_identical(self, sample_folded_profile: str) -> None:
        compiler = FlamegraphCompiler()
        diff = compiler.diff(sample_folded_profile, sample_folded_profile)
        assert diff.total_delta == 0
        assert len(diff.regressions) == 0
        assert len(diff.improvements) == 0

    def test_diff_with_regression(self, sample_folded_profile: str) -> None:
        # Create a profile with a regression (more samples in func_c)
        regressed = sample_folded_profile.replace("func_c 100", "func_c 200")
        compiler = FlamegraphCompiler()
        diff = compiler.diff(sample_folded_profile, regressed)
        assert diff.total_delta > 0
        # func_c should show as regression (more CPU time)
        assert any("func_c" in r.function for r in diff.regressions)

    def test_diff_with_improvement(self, sample_folded_profile: str) -> None:
        # Create a profile with improvement (fewer samples in func_c)
        improved = sample_folded_profile.replace("func_c 100", "func_c 50")
        compiler = FlamegraphCompiler()
        diff = compiler.diff(sample_folded_profile, improved)
        assert diff.total_delta < 0
        assert any("func_c" in i.function for i in diff.improvements)

    def test_diff_new_function(self, sample_folded_profile: str) -> None:
        # Add a completely new function
        new_func = sample_folded_profile + "\nfunc_new;func_sub 75"
        compiler = FlamegraphCompiler()
        diff = compiler.diff(sample_folded_profile, new_func)
        assert any("func_new" in n.function for n in diff.new_functions)

    def test_diff_removed_function(self, sample_folded_profile: str) -> None:
        # Remove a function
        removed = sample_folded_profile.replace("func_x;func_y 75\n", "")
        compiler = FlamegraphCompiler()
        diff = compiler.diff(sample_folded_profile, removed)
        assert any("func_y" in r.function for r in diff.removed_functions)


class TestSpeedscopeParsing:
    """Tests for parsing speedscope JSON format."""

    def test_parse_speedscope_json(self) -> None:
        """Test parsing a speedscope JSON profile."""
        # Create a minimal speedscope JSON
        speedscope_data = {
            "$schema": "https://www.speedscope.app/file-format-schema.json",
            "type": "evented",
            "name": "Test Profile",
            "unit": "nanoseconds",
            "startTime": 1000000000,
            "endTime": 2000000000,
            "events": [
                {
                    "type": "sample",
                    "at": 1000000000,
                    "thread": "1",
                    "stack": [0, 1, 2]
                },
                {
                    "type": "sample",
                    "at": 1001000000,
                    "thread": "1",
                    "stack": [0, 1, 2]
                },
                {
                    "type": "sample",
                    "at": 1002000000,
                    "thread": "1",
                    "stack": [0, 1, 3]
                }
            ],
            "profiles": [
                {
                    "type": "evented",
                    "name": "Thread 1",
                    "unit": "nanoseconds",
                    "startTime": 1000000000,
                    "endTime": 2000000000,
                    "events": [0, 1, 2]
                }
            ],
            "shared": {
                "frames": [
                    {"function": 0, "line": 10, "column": 0},
                    {"function": 1, "line": 20, "column": 0},
                    {"function": 2, "line": 30, "column": 0},
                    {"function": 3, "line": 40, "column": 0}
                ],
                "functions": [
                    {"name": "main", "file": 0},
                    {"name": "func_a", "file": 0},
                    {"name": "func_b", "file": 0},
                    {"name": "func_c", "file": 0}
                ],
                "files": [
                    {"name": "test.py"}
                ]
            }
        }

        json_text = json.dumps(speedscope_data)
        profile = FoldedProfile.from_speedscope_json(json_text)

        # Verify parsing
        assert profile.total_samples == 3
        assert len(profile.stacks) == 2  # Two unique stacks

        # Check function totals
        totals = profile.function_totals()
        assert totals["main"] == 3
        assert totals["func_a"] == 3
        assert totals["func_b"] == 2
        assert totals["func_c"] == 1

        # Verify folded output (flamegraph.pl format is leaf-first: func_b;func_a;main)
        folded = profile.to_folded()
        assert "func_b;func_a;main 2" in folded
        assert "func_c;func_a;main 1" in folded

    def test_parse_speedscope_file(self, tmp_path: Path) -> None:
        """Test parsing speedscope JSON from file."""
        speedscope_data = {
            "$schema": "https://www.speedscope.app/file-format-schema.json",
            "type": "evented",
            "name": "Test Profile",
            "unit": "nanoseconds",
            "startTime": 1000000000,
            "endTime": 2000000000,
            "events": [
                {
                    "type": "sample",
                    "at": 1000000000,
                    "thread": "1",
                    "stack": [0, 1]
                }
            ],
            "profiles": [
                {
                    "type": "evented",
                    "name": "Thread 1",
                    "unit": "nanoseconds",
                    "startTime": 1000000000,
                    "endTime": 2000000000,
                    "events": [0]
                }
            ],
            "shared": {
                "frames": [
                    {"function": 0, "line": 10, "column": 0},
                    {"function": 1, "line": 20, "column": 0}
                ],
                "functions": [
                    {"name": "main", "file": 0},
                    {"name": "worker", "file": 0}
                ],
                "files": [
                    {"name": "test.py"}
                ]
            }
        }

        json_file = tmp_path / "profile.speedscope.json"
        json_file.write_text(json.dumps(speedscope_data))

        profile = FoldedProfile.from_speedscope_file(json_file)
        assert profile.total_samples == 1
        assert len(profile.stacks) == 1

    def test_top_functions(self) -> None:
        """Test getting top N functions by sample count."""
        speedscope_data = {
            "$schema": "https://www.speedscope.app/file-format-schema.json",
            "type": "evented",
            "name": "Test Profile",
            "unit": "nanoseconds",
            "startTime": 1000000000,
            "endTime": 2000000000,
            "events": [
                {"type": "sample", "at": 1000000000, "thread": "1", "stack": [0, 1, 2]},
                {"type": "sample", "at": 1001000000, "thread": "1", "stack": [0, 1, 2]},
                {"type": "sample", "at": 1002000000, "thread": "1", "stack": [0, 1, 3]},
                {"type": "sample", "at": 1003000000, "thread": "1", "stack": [0, 1, 3]},
                {"type": "sample", "at": 1004000000, "thread": "1", "stack": [0, 1, 4]},
            ],
            "profiles": [
                {"type": "evented", "name": "Thread 1", "unit": "nanoseconds", "startTime": 1000000000, "endTime": 2000000000, "events": [0, 1, 2, 3, 4]}
            ],
            "shared": {
                "frames": [
                    {"function": 0, "line": 10, "column": 0},
                    {"function": 1, "line": 20, "column": 0},
                    {"function": 2, "line": 30, "column": 0},
                    {"function": 3, "line": 40, "column": 0},
                    {"function": 4, "line": 50, "column": 0}
                ],
                "functions": [
                    {"name": "main", "file": 0},
                    {"name": "loop", "file": 0},
                    {"name": "func_a", "file": 0},
                    {"name": "func_b", "file": 0},
                    {"name": "func_c", "file": 0}
                ],
                "files": [{"name": "test.py"}]
            }
        }

        json_text = json.dumps(speedscope_data)
        profile = FoldedProfile.from_speedscope_json(json_text)

        top = profile.top_functions(3)
        # func_a and func_b have 2 samples each, func_c has 1, main and loop have 5
        # Order is by count, then by name for ties
        assert top[0][1] == 5  # main or loop with 5 samples
        assert top[1][1] == 5  # main or loop with 5 samples
        # Next should be func_a or func_b (2 samples each)
        assert top[2][1] == 2
