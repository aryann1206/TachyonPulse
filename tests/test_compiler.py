"""
Tests for the compiler module (flamegraph parsing and diffing).
"""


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
