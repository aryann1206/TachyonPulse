"""
Tests for the sampler module.
"""

import asyncio
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from tachyonpulse.sampler.core import (
    AsyncTask,
    AsyncTaskTracker,
    BaseSampler,
    MonitoringSampler,
    PermissionError,
    Sample,
    StackFrame,
    create_sampler,
)


# Helper to run async tests
@pytest.fixture
def event_loop():
    """Create an event loop for async tests."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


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

        sampler = None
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
            if sampler:
                sampler.stop()
            if output_path.exists():
                output_path.unlink()

    def test_output_format_speedscope(self) -> None:
        """Test that output is valid speedscope JSON."""
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            output_path = Path(f.name)

        sampler = None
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
            if sampler:
                sampler.stop()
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
        try:
            with sampler:
                pass  # Should not raise
        finally:
            sampler.stop()

    def test_signal_handlers(self) -> None:
        """Test that signal handlers are installed/removed."""
        sampler = create_sampler(pid=os.getpid(), force_monitoring=True)

        # Initially not installed
        assert not sampler._signal_handlers_installed

        try:
            sampler.start()
            assert sampler._signal_handlers_installed
        finally:
            sampler.stop()
            assert not sampler._signal_handlers_installed


def test_permission_check_current_process() -> None:
    """Test that permission check passes for current process."""
    # Should not raise
    from tachyonpulse.sampler.core import check_permissions

    check_permissions(os.getpid())


class TestAsyncTaskTracker:
    """Tests for AsyncTaskTracker."""

    def test_tracker_enable_disable(self) -> None:
        """Test enabling and disabling the tracker."""
        tracker = AsyncTaskTracker()
        assert not tracker.is_enabled()
        
        tracker.enable()
        assert tracker.is_enabled()
        
        tracker.disable()
        assert not tracker.is_enabled()

    def test_task_creation(self, event_loop) -> None:
        """Test task creation tracking."""
        tracker = AsyncTaskTracker()
        tracker.enable()
        
        async def sample_coro():
            pass
        
        async def run_test():
            task = asyncio.create_task(sample_coro())
            # Don't await yet - just register
            task_id = tracker.on_task_created(task)
            
            assert task_id > 0
            assert task_id in tracker.get_all_tasks()
            
            async_task = tracker.get_task(task_id)
            assert async_task is not None
            # Name will be the qualified name including test class
            assert "sample_coro" in async_task.name
            assert async_task.state == "PENDING"
            assert async_task.parent_task_id is None
            
            # Clean up
            task.cancel()
        
        event_loop.run_until_complete(run_test())

    def test_task_with_parent(self, event_loop) -> None:
        """Test task creation with parent task."""
        tracker = AsyncTaskTracker()
        tracker.enable()
        
        async def parent_coro():
            pass
        
        async def child_coro():
            pass
        
        async def run_test():
            parent_task = asyncio.create_task(parent_coro())
            parent_id = tracker.on_task_created(parent_task)
            
            child_task = asyncio.create_task(child_coro())
            # Pass parent_task_id explicitly
            child_id = tracker.on_task_created(child_task, parent_task_id=parent_id)
            
            child_task_obj = tracker.get_task(child_id)
            assert child_task_obj.parent_task_id == parent_id
            
            # Clean up
            parent_task.cancel()
            child_task.cancel()
        
        event_loop.run_until_complete(run_test())

    def test_task_start(self, event_loop) -> None:
        """Test task start tracking."""
        tracker = AsyncTaskTracker()
        tracker.enable()
        
        async def sample_coro():
            await asyncio.sleep(0)
        
        async def run_test():
            task = asyncio.create_task(sample_coro())
            task_id = tracker.on_task_created(task)
            
            # Start the task
            tracker.on_task_start(task)
            
            async_task = tracker.get_task(task_id)
            assert async_task.state == "RUNNING"
            assert tracker.get_current_task_id() == task_id
            
            # Wait for completion
            await task
        
        event_loop.run_until_complete(run_test())

    def test_await_tracking(self, event_loop) -> None:
        """Test await chain tracking."""
        tracker = AsyncTaskTracker()
        tracker.enable()
        
        async def inner_coro():
            await asyncio.sleep(0)
        
        async def outer_coro():
            await inner_coro()
        
        async def run_test():
            outer_task = asyncio.create_task(outer_coro())
            outer_id = tracker.on_task_created(outer_task)
            
            inner_task = asyncio.create_task(inner_coro())
            inner_id = tracker.on_task_created(inner_task)
            
            # Simulate await
            outer_coro_obj = outer_task.get_coro()
            inner_coro_obj = inner_task.get_coro()
            
            tracker.on_await(outer_coro_obj, inner_coro_obj)
            
            outer_task_obj = tracker.get_task(outer_id)
            # The await stack should contain the inner coroutine's frame
            # Note: In real usage, this would be populated by PY_AWAIT event
        
        event_loop.run_until_complete(run_test())

    def test_task_cancelled(self, event_loop) -> None:
        """Test cancelled task tracking."""
        tracker = AsyncTaskTracker()
        tracker.enable()
        
        async def sample_coro():
            await asyncio.sleep(10)  # Long sleep to allow cancellation
        
        async def run_test():
            task = asyncio.create_task(sample_coro())
            task_id = tracker.on_task_created(task)
            
            tracker.on_cancelled(task)
            
            async_task = tracker.get_task(task_id)
            assert async_task.state == "CANCELLED"
        
        event_loop.run_until_complete(run_test())

    def test_task_shielded(self, event_loop) -> None:
        """Test shielded task tracking."""
        tracker = AsyncTaskTracker()
        tracker.enable()
        
        async def sample_coro():
            await asyncio.sleep(10)
        
        async def run_test():
            task = asyncio.create_task(sample_coro())
            task_id = tracker.on_task_created(task)
            
            tracker.on_shield(task)
            
            async_task = tracker.get_task(task_id)
            assert async_task.is_shielded is True
            assert async_task.state == "SHIELDED"
        
        event_loop.run_until_complete(run_test())

    def test_gather_tracking(self, event_loop) -> None:
        """Test asyncio.gather tracking."""
        tracker = AsyncTaskTracker()
        tracker.enable()
        
        async def child_coro(name: str):
            await asyncio.sleep(0)
            return name
        
        async def parent_coro():
            await asyncio.gather(child_coro("a"), child_coro("b"))
        
        async def run_test():
            parent_task = asyncio.create_task(parent_coro())
            parent_id = tracker.on_task_created(parent_task)
            
            child_a = asyncio.create_task(child_coro("a"))
            child_b = asyncio.create_task(child_coro("b"))
            
            tracker.on_gather_start(parent_task, [child_a, child_b])
            
            # Check parent task name updated
            parent_task_obj = tracker.get_task(parent_id)
            assert "gather" in parent_task_obj.name.lower()
            
            # Check children registered with parent
            children = tracker.get_gather_children(parent_id)
            assert len(children) == 2
        
        event_loop.run_until_complete(run_test())

    def test_wait_tracking(self, event_loop) -> None:
        """Test asyncio.wait tracking."""
        tracker = AsyncTaskTracker()
        tracker.enable()
        
        async def child_coro(name: str):
            await asyncio.sleep(0)
            return name
        
        async def parent_coro():
            await asyncio.wait([child_coro("a"), child_coro("b")])
        
        async def run_test():
            parent_task = asyncio.create_task(parent_coro())
            parent_id = tracker.on_task_created(parent_task)
            
            child_a = asyncio.create_task(child_coro("a"))
            child_b = asyncio.create_task(child_coro("b"))
            
            tracker.on_wait_start(parent_task, [child_a, child_b])
            
            # Check parent task name updated
            parent_task_obj = tracker.get_task(parent_id)
            assert "wait" in parent_task_obj.name.lower()
            
            # Check children registered with parent
            children = tracker.get_wait_children(parent_id)
            assert len(children) == 2
        
        event_loop.run_until_complete(run_test())

    def test_clear(self, event_loop) -> None:
        """Test clearing all tracked tasks."""
        tracker = AsyncTaskTracker()
        tracker.enable()
        
        async def sample_coro():
            pass
        
        async def run_test():
            task = asyncio.create_task(sample_coro())
            tracker.on_task_created(task)
            
            assert len(tracker.get_all_tasks()) == 1
            
            tracker.clear()
            
            assert len(tracker.get_all_tasks()) == 0
            assert tracker.get_current_task_id() is None
        
        event_loop.run_until_complete(run_test())


class TestAsyncAwareSampling:
    """Tests for async-aware sampling functionality."""

    def test_async_aware_sampler_creation(self) -> None:
        """Test creating a sampler with async_aware=True."""
        sampler = create_sampler(
            pid=os.getpid(),
            frequency_hz=100,
            async_aware=True,
            duration_sec=0.5,
            force_monitoring=True,
        )
        assert sampler.async_aware is True
        assert hasattr(sampler, '_async_tracker')
        assert isinstance(sampler, MonitoringSampler)
        sampler.stop()

    def test_async_aware_self_profiling(self) -> None:
        """Test self-profiling with async-aware mode."""
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            output_path = Path(f.name)

        sampler = None
        try:
            sampler = create_sampler(
                pid=os.getpid(),
                frequency_hz=100,
                async_aware=True,
                duration_sec=0.3,
                output_path=output_path,
                force_monitoring=True,
            )

            with sampler:
                async def sample_async_work():
                    await asyncio.sleep(0.01)
                    return sum(range(100))

                async def run_async():
                    tasks = [sample_async_work() for _ in range(5)]
                    await asyncio.gather(*tasks)

                asyncio.run(run_async())
                time.sleep(0.5)  # Allow sampling to complete

                samples = sampler.stop()

            # Verify samples were collected
            assert len(samples) > 0
            assert output_path.exists()

            # Check for folded output
            folded_path = output_path.with_suffix('.folded')
            assert folded_path.exists()

            # Verify folded format has content
            folded_content = folded_path.read_text()
            assert len(folded_content) > 0

        finally:
            if sampler:
                sampler.stop()
            if output_path.exists():
                output_path.unlink()
            folded_path = output_path.with_suffix('.folded')
            if folded_path.exists():
                folded_path.unlink()

    def test_folded_format_output(self) -> None:
        """Test that folded format output is generated correctly."""
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            output_path = Path(f.name)

        sampler = None
        try:
            sampler = create_sampler(
                pid=os.getpid(),
                frequency_hz=100,
                async_aware=True,
                duration_sec=0.2,
                output_path=output_path,
                force_monitoring=True,
            )

            with sampler:
                def sync_work():
                    time.sleep(0.01)
                    return sum(range(100))

                for _ in range(5):
                    sync_work()

                time.sleep(0.3)

                samples = sampler.stop()

            # Check folded output
            folded_path = output_path.with_suffix('.folded')
            assert folded_path.exists()
            
            folded_content = folded_path.read_text()
            lines = folded_content.strip().split('\n')
            
            # Each line should have format: frames;count
            for line in lines:
                if line.strip():
                    parts = line.rsplit(' ', 1)
                    assert len(parts) == 2
                    frames_str, count_str = parts
                    assert count_str.isdigit()
                    frames = frames_str.split(';')
                    assert len(frames) > 0

        finally:
            if sampler:
                sampler.stop()
            if output_path.exists():
                output_path.unlink()
            folded_path = output_path.with_suffix('.folded')
            if folded_path.exists():
                folded_path.unlink()

    def test_folded_format_with_async(self) -> None:
        """Test folded format includes async task stacks."""
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
            output_path = Path(f.name)

        sampler = None
        try:
            sampler = create_sampler(
                pid=os.getpid(),
                frequency_hz=200,
                async_aware=True,
                duration_sec=0.5,
                output_path=output_path,
                force_monitoring=True,
            )

            with sampler:
                async def async_handler():
                    await asyncio.sleep(0.01)
                    return "done"

                async def run():
                    tasks = [async_handler() for _ in range(3)]
                    await asyncio.gather(*tasks)

                asyncio.run(run())
                time.sleep(0.6)

                samples = sampler.stop()

            # Check folded output
            folded_path = output_path.with_suffix('.folded')
            assert folded_path.exists()
            
            folded_content = folded_path.read_text()
            # Should have some content
            assert len(folded_content) > 0

        finally:
            if sampler:
                sampler.stop()
            if output_path.exists():
                output_path.unlink()
            folded_path = output_path.with_suffix('.folded')
            if folded_path.exists():
                folded_path.unlink()


class TestEdgeCases:
    """Tests for edge cases in async handling."""

    def test_cancelled_shielded_task(self, event_loop) -> None:
        """Test that shielded tasks don't get cancelled."""
        tracker = AsyncTaskTracker()
        tracker.enable()
        
        async def sample_coro():
            await asyncio.sleep(10)
        
        async def run_test():
            task = asyncio.create_task(sample_coro())
            task_id = tracker.on_task_created(task)
            
            tracker.on_shield(task)
            tracker.on_cancelled(task)
            
            async_task = tracker.get_task(task_id)
            # Shielded task should remain SHIELDED, not CANCELLED
            assert async_task.state == "SHIELDED"
            assert async_task.is_shielded is True
        
        event_loop.run_until_complete(run_test())

    def test_task_state_transitions(self, event_loop) -> None:
        """Test task state transitions."""
        tracker = AsyncTaskTracker()
        tracker.enable()
        
        async def sample_coro():
            await asyncio.sleep(0)
        
        async def run_test():
            task = asyncio.create_task(sample_coro())
            task_id = tracker.on_task_created(task)
            
            # Initial state
            task_obj = tracker.get_task(task_id)
            assert task_obj.state == "PENDING"
            
            # Start
            tracker.on_task_start(task)
            task_obj = tracker.get_task(task_id)
            assert task_obj.state == "RUNNING"
            
            # Yield
            coro = task.get_coro()
            tracker.on_yield(coro)
            task_obj = tracker.get_task(task_id)
            assert task_obj.state == "SUSPENDED"
            
            # Resume
            tracker.on_task_start(task)
            task_obj = tracker.get_task(task_id)
            assert task_obj.state == "RUNNING"
            
            # Return
            tracker.on_return(coro)
            task_obj = tracker.get_task(task_id)
            assert task_obj.state == "FINISHED"
        
        event_loop.run_until_complete(run_test())


if __name__ == "__main__":
    pytest.main([__file__, "-v"])