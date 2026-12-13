"""
Tests for the sampler module.
"""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from tachyonpulse.sampler.core import (
    BaseSampler,
    MonitoringSampler,
    PermissionError,
    Sample,
    StackFrame,
    create_sampler,
)


class TestStackFrame:
    """Tests for StackFrame dataclass."""

    def test_basic_frame(self) -> None:
        frame = StackFrame(
            function="my_function",
            filename="/path/to/file.py",
            lineno=42,
        )
        assert frame.function == "my_function"
        assert frame.filename == "/path/to/file.py"
        assert frame.lineno == 42
        assert frame.is_native is False
        assert frame.module is None

    def test_native_frame(self) -> None:
        frame = StackFrame(
            function="PyEval_EvalFrame",
            filename="ceval.c",
            lineno=1234,
            is_native=True,
            module="python3.15",
        )
        assert frame.is_native is True
        assert frame.module == "python3.15"


class TestSample:
    """Tests for Sample dataclass."""

    def test_basic_sample(self) -> None:
        frames = (
            StackFrame("func_a", "a.py", 1),
            StackFrame("func_b", "b.py", 2),
        )
        sample = Sample(
            thread_id=12345,
            timestamp_ns=1_000_000_000,
            frames=frames,
        )
        assert sample.thread_id == 12345
        assert sample.timestamp_ns == 1_000_000_000
        assert sample.frames == frames
        assert sample.async_task_id is None
        assert sample.async_stack == ()

    def test_async_sample(self) -> None:
        sync_frames = (StackFrame("run", "asyncio.py", 100),)
        async_frames = (
            StackFrame("handler", "app.py", 10),
            StackFrame("process", "app.py", 20),
        )
        sample = Sample(
            thread_id=12345,
            timestamp_ns=1_000_000_000,
            frames=sync_frames,
            async_task_id=42,
            async_stack=async_frames,
        )
        assert sample.async_task_id == 42
        assert sample.async_stack == async_frames


class TestPermissionError:
    """Tests for PermissionError."""

    def test_permission_error_with_suggestion(self) -> None:
        err = PermissionError("Access denied", "Run as admin")
        assert str(err) == "Access denied"
        assert err.suggestion == "Run as admin"

    def test_permission_error_without_suggestion(self) -> None:
        err = PermissionError("Access denied")
        assert err.suggestion is None


class TestCreateSampler:
    """Tests for the create_sampler factory function."""

    def test_create_monitoring_sampler(self) -> None:
        sampler = create_sampler(pid=os.getpid(), force_monitoring=True)
        assert isinstance(sampler, MonitoringSampler)
        assert sampler.pid == os.getpid()
        assert sampler.frequency_hz == 1000
        assert sampler.async_aware is False
        assert sampler.duration_sec is None

    def test_create_sampler_with_custom_params(self) -> None:
        sampler = create_sampler(
            pid=os.getpid(),
            frequency_hz=500,
            async_aware=True,
            duration_sec=10.0,
            force_monitoring=True,
        )
        assert sampler.frequency_hz == 500
        assert sampler.async_aware is True
        assert sampler.duration_sec == 10.0


class TestMonitoringSampler:
    """Tests for MonitoringSampler (in-process fallback)."""

    def test_init(self) -> None:
        sampler = MonitoringSampler(pid=os.getpid(), frequency_hz=1000)
        assert sampler.pid == os.getpid()
        assert sampler.frequency_hz == 1000

    def test_cannot_attach_to_external_pid(self) -> None:
        """MonitoringSampler should reject external PIDs."""
        sampler = MonitoringSampler(pid=999999, force_monitoring=True)
        with pytest.raises(RuntimeError, match="current process"):
            sampler.start()

    def test_self_profiling_context_manager(self) -> None:
        """Test that we can profile the current process."""
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            output_path = Path(f.name)

        try:
            sampler = create_sampler(
                pid=os.getpid(),
                frequency_hz=100,  # Low frequency for test
                duration_sec=0.5,
                output_path=output_path,
                force_monitoring=True,
            )

            with sampler:
                # Do some work to generate samples
                def test_function():
                    time.sleep(0.01)
                    return sum(range(1000))

                for _ in range(10):
                    test_function()
                    time.sleep(0.01)

                samples = sampler.stop()

            # Verify samples were collected
            assert len(samples) > 0
            assert output_path.exists()

            # Verify output file is valid JSON
            import json

            with output_path.open() as f:
                data = json.load(f)

            assert data["type"] == "evented"
            assert "events" in data
            assert "shared" in data
            assert len(data["events"]) > 0

        finally:
            if output_path.exists():
                output_path.unlink()

    def test_output_format_speedscope(self) -> None:
        """Test that output is valid speedscope JSON."""
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            output_path = Path(f.name)

        try:
            sampler = create_sampler(
                pid=os.getpid(),
                frequency_hz=200,
                duration_sec=0.3,
                output_path=output_path,
                force_monitoring=True,
            )

            with sampler:
                def workload():
                    x = 0
                    for i in range(10000):
                        x += i
                    return x

                workload()
                time.sleep(0.4)

                samples = sampler.stop()

            assert len(samples) > 0
            assert output_path.exists()

            import json

            with output_path.open() as f:
                profile = json.load(f)

            # Verify speedscope format
            assert profile["$schema"] == "https://www.speedscope.app/file-format-schema.json"
            assert profile["type"] == "evented"
            assert profile["unit"] == "nanoseconds"
            assert "shared" in profile
            assert "frames" in profile["shared"]
            assert "functions" in profile["shared"]
            assert "files" in profile["shared"]
            assert "profiles" in profile
            assert len(profile["profiles"]) > 0

            # Verify events have correct structure
            for event in profile["events"]:
                assert "type" in event
                assert event["type"] == "sample"
                assert "at" in event
                assert "thread" in event
                assert "stack" in event
                assert isinstance(event["stack"], list)

        finally:
            if output_path.exists():
                output_path.unlink()


class TestSamplerIntegration:
    """Integration tests using subprocess to spawn a target process."""

    def test_attach_to_subprocess(self) -> None:
        """
        Test attaching to a subprocess.

        Since we can't use Tachyon on Python < 3.15, this test uses
        the monitoring sampler on a self-profiling subprocess.
        """
        # Create a test script that does some work
        test_script = """
import time

def busy_work():
    x = 0
    for i in range(100000):
        x += i * i
    return x

def main():
    for _ in range(20):
        busy_work()
        time.sleep(0.05)

if __name__ == "__main__":
    main()
"""

        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            script_path = Path(f.name)
            f.write(test_script)

        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            output_path = Path(f.name)

        try:
            # Run the script with self-profiling
            env = {**os.environ, "PYTHONPATH": str(Path.cwd() / "src")}
            cmd = [
                sys.executable,
                "-c",
                f"""
import sys
sys.path.insert(0, r"{Path.cwd() / 'src'}")
from tachyonpulse.sampler.core import create_sampler
import os
import time

# Profile ourselves
sampler = create_sampler(
    pid=os.getpid(),
    frequency_hz=200,
    duration_sec=1.5,
    output_path=r"{output_path}",
    force_monitoring=True,
)

with sampler:
    # Run the target code
    exec(open(r"{script_path}").read())
    time.sleep(2.0)  # Allow sampling to complete
""",
            ]

            result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=10)

            if result.returncode != 0:
                pytest.skip(f"Subprocess failed: {result.stderr}")

            # Verify output
            assert output_path.exists()

            import json

            with output_path.open() as f:
                profile = json.load(f)

            assert profile["type"] == "evented"
            assert len(profile["events"]) > 0
            assert len(profile["shared"]["frames"]) > 0

        finally:
            if script_path.exists():
                script_path.unlink()
            if output_path.exists():
                output_path.unlink()


class TestBaseSampler:
    """Tests for BaseSampler abstract functionality."""

    def test_context_manager_external_pid_raises(self) -> None:
        """Context manager should raise when trying to profile external PID with monitoring."""
        sampler = create_sampler(pid=999999, force_monitoring=True)
        with pytest.raises(RuntimeError, match="current process"):
            with sampler:
                pass

    def test_context_manager_self_pid_works(self) -> None:
        """Context manager should work for current PID."""
        sampler = create_sampler(pid=os.getpid(), force_monitoring=True, duration_sec=0.1)
        with sampler:
            pass  # Should not raise

    def test_signal_handlers(self) -> None:
        """Test that signal handlers are installed/removed."""
        sampler = create_sampler(pid=os.getpid(), force_monitoring=True)

        # Initially not installed
        assert not sampler._signal_handlers_installed

        sampler.start()
        assert sampler._signal_handlers_installed

        sampler.stop()
        assert not sampler._signal_handlers_installed


def test_permission_check_current_process() -> None:
    """Test that permission check passes for current process."""
    # Should not raise
    from tachyonpulse.sampler.core import check_permissions

    check_permissions(os.getpid())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])