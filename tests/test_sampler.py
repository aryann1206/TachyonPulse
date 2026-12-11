"""
Tests for the sampler module.
"""

import pytest

from tachyonpulse.sampler.core import Sample, Sampler, StackFrame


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


class TestSampler:
    """Tests for Sampler class."""

    def test_init(self) -> None:
        sampler = Sampler(pid=1234, frequency_hz=1000, async_aware=True, duration_sec=30.0)
        assert sampler.pid == 1234
        assert sampler.frequency_hz == 1000
        assert sampler.async_aware is True
        assert sampler.duration_sec == 30.0

    def test_context_manager(self) -> None:
        sampler = Sampler(pid=1234)
        with pytest.raises(NotImplementedError):
            with sampler:
                pass

    def test_start_stop_not_implemented(self) -> None:
        sampler = Sampler(pid=1234)
        with pytest.raises(NotImplementedError):
            sampler.start()
        # stop() should work but returns empty list since start wasn't called
        assert sampler.stop() == []
