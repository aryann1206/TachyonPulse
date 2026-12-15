"""
Core sampler implementation — PID attachment and statistical sampling.

This module implements the Tachyon profiler integration for Python 3.15+ (PEP 799)
with a fallback to sys.monitoring for earlier Python versions.
"""

from __future__ import annotations

import os
import signal
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from types import FrameType

# Check for Python 3.15+ Tachyon profiler
HAS_TACHYON = hasattr(sys, "_tachyon")

# Platform detection
IS_WINDOWS = sys.platform == "win32"
IS_LINUX = sys.platform == "linux"


@dataclass(slots=True, frozen=True)
class StackFrame:
    """A single frame in a captured stack trace."""

    function: str
    filename: str
    lineno: int
    is_native: bool = False
    module: str | None = None


@dataclass(slots=True, frozen=True)
class Sample:
    """A single statistical profile sample."""

    thread_id: int
    timestamp_ns: int
    frames: tuple[StackFrame, ...]
    async_task_id: int | None = None
    async_stack: tuple[StackFrame, ...] = field(default_factory=tuple)


class PermissionError(Exception):
    """Raised when insufficient permissions to attach to target process."""

    def __init__(self, message: str, suggestion: str | None = None) -> None:
        super().__init__(message)
        self.suggestion = suggestion


def check_permissions(pid: int) -> None:
    """
    Check if we have permission to attach to the target process.

    On Linux, checks CAP_SYS_PTRACE and ptrace_scope.
    On Windows, checks for debug privileges.
    """
    if IS_WINDOWS:
        # On Windows, we need SeDebugPrivilege or be the same user
        # For now, just check if process exists
        try:
            import psutil

            proc = psutil.Process(pid)
            proc.name()  # This will fail if no permission
        except psutil.AccessDenied as e:
            raise PermissionError(
                f"Access denied to process {pid}. Run as Administrator.",
                "Run terminal as Administrator or use 'runas /user:Administrator'",
            ) from e
        except psutil.NoSuchProcess as e:
            raise ProcessLookupError(f"Process {pid} not found") from e
        return

    # Linux permission checks
    if os.geteuid() == 0:
        return  # Root has all permissions

    # Check ptrace_scope
    try:
        with open("/proc/sys/kernel/yama/ptrace_scope", "r") as f:
            scope = int(f.read().strip())
        if scope > 0:
            # ptrace_scope 1 = only parent can ptrace, 2 = admin only, 3 = no ptrace
            raise PermissionError(
                f"ptrace_scope is {scope}, preventing attachment to arbitrary PIDs.",
                "Run with sudo, or set ptrace_scope to 0: "
                "echo 0 | sudo tee /proc/sys/kernel/yama/ptrace_scope",
            )
    except (FileNotFoundError, ValueError, PermissionError):
        # File might not exist on non-Yama systems
        pass

    # Check if we can ptrace the target (CAP_SYS_PTRACE)
    try:
        import psutil

        proc = psutil.Process(pid)
        # Try to read something that requires ptrace-like access
        proc.threads()
    except psutil.AccessDenied as e:
        raise PermissionError(
            f"Insufficient permissions to inspect process {pid}. "
            "Missing CAP_SYS_PTRACE or ptrace_scope restriction.",
            "Run with sudo, or grant CAP_SYS_PTRACE: "
            "sudo setcap cap_sys_ptrace+ep $(readlink -f $(which python3))",
        ) from e
    except psutil.NoSuchProcess as e:
        raise ProcessLookupError(f"Process {pid} not found") from e


def _capture_python_stack(frame: FrameType | None, limit: int = 100) -> list[StackFrame]:
    """Capture Python stack frames from a frame object."""
    frames = []
    current = frame
    depth = 0

    while current is not None and depth < limit:
        code = current.f_code
        frames.append(
            StackFrame(
                function=code.co_name,
                filename=code.co_filename,
                lineno=current.f_lineno,
                is_native=False,
                module=code.co_filename,
            )
        )
        current = current.f_back
        depth += 1

    return frames


def _capture_native_stack() -> list[StackFrame]:
    """
    Capture native (C) stack frames using frame pointers (PEP 831).

    This is a placeholder for the actual implementation which would use
    libunwind or similar on Linux, or StackWalk64 on Windows.
    """
    # For now, return empty - actual implementation would use:
    # - libunwind on Linux with frame pointers
    # - StackWalk64 on Windows
    # - Python 3.15's _tachyon native stack walking
    return []


class BaseSampler:
    """Base class for samplers."""

    def __init__(
        self,
        pid: int,
        frequency_hz: int = 1000,
        async_aware: bool = False,
        duration_sec: float | None = None,
        output_path: Path | None = None,
        max_samples: int = 100000,
    ) -> None:
        self.pid = pid
        self.frequency_hz = frequency_hz
        self.async_aware = async_aware
        self.duration_sec = duration_sec
        self.output_path = output_path or Path("profile.samples")
        self._max_samples = max_samples
        # Use deque with maxlen for automatic ring buffer behavior
        self._samples: deque[Sample] = deque(maxlen=max_samples)
        self._running = False
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._sampling_thread: threading.Thread | None = None
        self._signal_handlers_installed = False

    def _install_signal_handlers(self) -> None:
        """Install handlers for graceful shutdown."""
        if self._signal_handlers_installed:
            return

        def signal_handler(signum: int, frame: FrameType | None) -> None:
            print(f"\nReceived signal {signum}, stopping sampler...")
            self.stop()

        try:
            signal.signal(signal.SIGINT, signal_handler)
            signal.signal(signal.SIGTERM, signal_handler)
            self._signal_handlers_installed = True
        except (ValueError, OSError):
            # Signals not available in this context (e.g., not main thread)
            pass

    def _remove_signal_handlers(self) -> None:
        """Remove signal handlers."""
        if not self._signal_handlers_installed:
            return

        try:
            signal.signal(signal.SIGINT, signal.SIG_DFL)
            signal.signal(signal.SIGTERM, signal.SIG_DFL)
            self._signal_handlers_installed = False
        except (ValueError, OSError):
            pass

    def start(self) -> None:
        """Start sampling the target process."""
        check_permissions(self.pid)
        self._running = True
        self._stop_event.clear()
        self._install_signal_handlers()

    def stop(self) -> list[Sample]:
        """Stop sampling and return collected samples."""
        self._running = False
        self._stop_event.set()

        if self._sampling_thread and self._sampling_thread.is_alive():
            self._sampling_thread.join(timeout=5.0)

        self._remove_signal_handlers()
        self._flush_samples()
        # Convert deque to list for return value
        return list(self._samples)

    def _flush_samples(self) -> None:
        """Write samples to output file."""
        if not self._samples:
            return

        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_speedscope_json(self.output_path)

    def _write_speedscope_json(self, path: Path) -> None:
        """Write samples in speedscope JSON format."""
        import json

        # Build speedscope format
        # See: https://www.speedscope.app/file-format/
        profile = {
            "$schema": "https://www.speedscope.app/file-format-schema.json",
            "type": "evented",
            "name": f"TachyonPulse profile of PID {self.pid}",
            "unit": "nanoseconds",
            "startTime": min(s.timestamp_ns for s in self._samples) if self._samples else 0,
            "endTime": max(s.timestamp_ns for s in self._samples) if self._samples else 0,
            "events": [],
            "profiles": [],
            "shared": {
                "frames": [],
                "functions": [],
                "files": [],
            },
        }

        # Deduplicate frames
        frame_to_idx: dict[tuple[str, str, int, bool], int] = {}
        function_to_idx: dict[tuple[str, int], int] = {}
        file_to_idx: dict[str, int] = {}

        def get_frame_idx(frame: StackFrame) -> int:
            key = (frame.function, frame.filename, frame.lineno, frame.is_native)
            if key not in frame_to_idx:
                file_idx = file_to_idx.get(frame.filename)
                if file_idx is None:
                    file_idx = len(profile["shared"]["files"])
                    file_to_idx[frame.filename] = file_idx
                    profile["shared"]["files"].append({"name": frame.filename})

                func_key = (frame.function, file_idx)
                if func_key not in function_to_idx:
                    func_idx = len(profile["shared"]["functions"])
                    function_to_idx[func_key] = func_idx
                    profile["shared"]["functions"].append(
                        {"name": frame.function, "file": file_idx}
                    )
                else:
                    func_idx = function_to_idx[func_key]

                frame_idx = len(profile["shared"]["frames"])
                frame_to_idx[key] = frame_idx
                profile["shared"]["frames"].append(
                    {"function": func_idx, "line": frame.lineno, "column": 0}
                )
            return frame_to_idx[key]

        # Convert samples to events
        for sample in self._samples:
            frame_indices = [get_frame_idx(f) for f in sample.frames]
            profile["events"].append(
                {
                    "type": "sample",
                    "at": sample.timestamp_ns,
                    "thread": str(sample.thread_id),
                    "stack": frame_indices,
                }
            )

            # Add async stack if present
            if sample.async_stack:
                async_frame_indices = [get_frame_idx(f) for f in sample.async_stack]
                profile["events"].append(
                    {
                        "type": "sample",
                        "at": sample.timestamp_ns,
                        "thread": f"async:{sample.async_task_id}",
                        "stack": async_frame_indices,
                    }
                )

        # Add profile metadata
        threads = set(str(s.thread_id) for s in self._samples)
        for async_sample in [s for s in self._samples if s.async_task_id is not None]:
            threads.add(f"async:{async_sample.async_task_id}")

        profile["profiles"] = [
            {
                "type": "evented",
                "name": f"Thread {t}",
                "unit": "nanoseconds",
                "startTime": profile["startTime"],
                "endTime": profile["endTime"],
                "events": [
                    i for i, e in enumerate(profile["events"]) if e["thread"] == t
                ],
            }
            for t in sorted(threads)
        ]

        with path.open("w", encoding="utf-8") as f:
            json.dump(profile, f, separators=(",", ":"))

    def __enter__(self) -> BaseSampler:
        self.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.stop()


class TachyonSampler(BaseSampler):
    """
    Sampler using Python 3.15's Tachyon profiler (PEP 799).

    This is the preferred implementation for Python 3.15+.
    """

    def __init__(
        self,
        pid: int,
        frequency_hz: int = 1000,
        async_aware: bool = False,
        duration_sec: float | None = None,
        output_path: Path | None = None,
        max_samples: int = 100000,
    ) -> None:
        super().__init__(
            pid=pid,
            frequency_hz=frequency_hz,
            async_aware=async_aware,
            duration_sec=duration_sec,
            output_path=output_path,
            max_samples=max_samples,
        )
        if not HAS_TACHYON:
            raise RuntimeError(
                "Tachyon profiler (sys._tachyon) not available. "
                "Requires Python 3.15+. Use MonitoringSampler as fallback."
            )

    def start(self) -> None:
        super().start()

        # Import the tachyon module
        import sys._tachyon as tachyon

        # Configure the profiler
        self._tachyon = tachyon

        # Set up sampling callback
        interval_ns = int(1_000_000_000 / self.frequency_hz)

        def sampling_callback(
            thread_id: int,
            timestamp_ns: int,
            python_frames: list[tuple[str, str, int]],  # (func, file, line)
            native_frames: list[tuple[str, str, int]],  # (func, file, line)
            async_task_id: int | None = None,
            async_frames: list[tuple[str, str, int]] | None = None,
        ) -> None:
            if not self._running:
                return

            frames = tuple(
                StackFrame(func, file, line, is_native=False, module=file)
                for func, file, line in python_frames
            )

            native_stack = tuple(
                StackFrame(func, file, line, is_native=True, module=file)
                for func, file, line in native_frames
            )

            all_frames = frames + native_stack

            async_stack = ()
            if async_frames and self.async_aware:
                async_stack = tuple(
                    StackFrame(func, file, line, is_native=False, module=file)
                    for func, file, line in async_frames
                )

            sample = Sample(
                thread_id=thread_id,
                timestamp_ns=timestamp_ns,
                frames=all_frames,
                async_task_id=async_task_id,
                async_stack=async_stack,
            )

            with self._lock:
                self._samples.append(sample)

        # Register with Tachyon profiler
        # API based on PEP 799 expected design
        try:
            self._tachyon.attach(
                pid=self.pid,
                interval_ns=interval_ns,
                callback=sampling_callback,
                async_aware=self.async_aware,
            )
        except Exception as e:
            self._running = False
            raise RuntimeError(f"Failed to attach Tachyon profiler: {e}") from e

        # If duration is set, schedule stop
        if self.duration_sec is not None:
            self._stop_event.clear()

            def duration_watcher() -> None:
                time.sleep(self.duration_sec)
                if self._running:
                    self.stop()

            self._sampling_thread = threading.Thread(target=duration_watcher, daemon=True)
            self._sampling_thread.start()

    def stop(self) -> list[Sample]:
        if hasattr(self, "_tachyon"):
            try:
                self._tachyon.detach(self.pid)
            except Exception:
                pass
        return super().stop()


class MonitoringSampler(BaseSampler):
    """
    Fallback sampler using sys.monitoring (Python 3.12+).

    This provides statistical sampling using the monitoring API,
    but runs in-process only (cannot attach to external PID).
    """

    def __init__(
        self,
        pid: int,
        frequency_hz: int = 1000,
        async_aware: bool = False,
        duration_sec: float | None = None,
        output_path: Path | None = None,
        force_monitoring: bool = False,
        max_samples: int = 100000,
    ) -> None:
        super().__init__(
            pid=pid,
            frequency_hz=frequency_hz,
            async_aware=async_aware,
            duration_sec=duration_sec,
            output_path=output_path,
            max_samples=max_samples,
        )
        self._tool_id = sys.monitoring.PROFILER_ID
        self._original_events = 0
        self._interval_ns = int(1_000_000_000 / self.frequency_hz)
        self._last_sample_ns = 0
        self._monitoring_started = False

    def start(self) -> None:
        if self.pid != os.getpid():
            raise RuntimeError(
                f"MonitoringSampler can only profile the current process (PID {os.getpid()}), "
                f"not PID {self.pid}. Use TachyonSampler on Python 3.15+ for external attachment."
            )

        super().start()

        # Register our tool
        sys.monitoring.use_tool_id(self._tool_id, "tachyonpulse")

        # Enable events we need for sampling
        events = (
            sys.monitoring.events.PY_START
            | sys.monitoring.events.PY_RESUME
            | sys.monitoring.events.PY_RETURN
            | sys.monitoring.events.PY_YIELD
        )
        self._original_events = sys.monitoring.get_events(self._tool_id)
        sys.monitoring.set_events(self._tool_id, events)

        # Register callback
        sys.monitoring.register_callback(
            self._tool_id, sys.monitoring.events.PY_START, self._on_py_start
        )
        sys.monitoring.register_callback(
            self._tool_id, sys.monitoring.events.PY_RESUME, self._on_py_resume
        )

        self._monitoring_started = True

        # Start sampling thread
        self._sampling_thread = threading.Thread(target=self._sampling_loop, daemon=True)
        self._sampling_thread.start()

        # Duration watcher
        if self.duration_sec is not None:

            def duration_watcher() -> None:
                time.sleep(self.duration_sec)
                if self._running:
                    self.stop()

            watcher = threading.Thread(target=duration_watcher, daemon=True)
            watcher.start()

    def _on_py_start(self, code, instruction_offset: int) -> None:
        """Track function entry for stack building."""
        # We'll use this to build async stack context
        pass

    def _on_py_resume(self, code, instruction_offset: int) -> None:
        """Track coroutine resume."""
        pass

    def _sampling_loop(self) -> None:
        """Main sampling loop using statistical timing."""
        while self._running and not self._stop_event.is_set():
            now_ns = time.time_ns()

            if now_ns - self._last_sample_ns >= self._interval_ns:
                self._take_sample()
                self._last_sample_ns = now_ns

            # Sleep for a short time to avoid busy-waiting
            sleep_ns = min(self._interval_ns // 10, 1_000_000)  # Max 1ms
            time.sleep(sleep_ns / 1_000_000_000)

    def _take_sample(self) -> None:
        """Take a single stack sample from all threads."""
        import threading as threading_mod

        # Get current thread's stack
        current_thread = threading_mod.current_thread()
        frame = sys._getframe()

        # Walk the stack
        python_frames = _capture_python_stack(frame)

        # Get thread ID
        thread_id = current_thread.ident or 0

        sample = Sample(
            thread_id=thread_id,
            timestamp_ns=time.time_ns(),
            frames=tuple(python_frames),
        )

        with self._lock:
            self._samples.append(sample)

    def stop(self) -> list[Sample]:
        # Disable monitoring only if it was started
        if self._monitoring_started:
            try:
                sys.monitoring.set_events(self._tool_id, sys.monitoring.events.NO_EVENTS)
                sys.monitoring.free_tool_id(self._tool_id)
            except Exception:
                pass  # Ignore errors during cleanup
            self._monitoring_started = False
        return super().stop()


def create_sampler(
    pid: int,
    frequency_hz: int = 1000,
    async_aware: bool = False,
    duration_sec: float | None = None,
    output_path: Path | None = None,
    force_monitoring: bool = False,
    max_samples: int = 100000,
) -> BaseSampler:
    """
    Factory function to create the appropriate sampler.

    Args:
        pid: Target process ID
        frequency_hz: Sampling frequency in Hz
        async_aware: Enable async-aware stack walking
        duration_sec: Sampling duration in seconds
        output_path: Output file path
        force_monitoring: Force use of monitoring sampler (for testing)
        max_samples: Maximum number of samples to keep in memory (ring buffer)

    Returns:
        A sampler instance appropriate for the current Python version
    """
    if not force_monitoring and HAS_TACHYON:
        return TachyonSampler(
            pid=pid,
            frequency_hz=frequency_hz,
            async_aware=async_aware,
            duration_sec=duration_sec,
            output_path=output_path,
            max_samples=max_samples,
        )
    else:
        return MonitoringSampler(
            pid=pid,
            frequency_hz=frequency_hz,
            async_aware=async_aware,
            duration_sec=duration_sec,
            output_path=output_path,
            max_samples=max_samples,
        )


# Re-export for backward compatibility
Sampler = create_sampler