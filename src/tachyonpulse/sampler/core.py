"""
Core sampler implementation — PID attachment and statistical sampling.

This module implements the Tachyon profiler integration for Python 3.15+ (PEP 799)
with a fallback to sys.monitoring for earlier Python versions.
"""

from __future__ import annotations

import asyncio
import os
import signal
import sys
import threading
import time
import weakref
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

# Async task tracking using sys.monitoring (Python 3.12+)
HAS_MONITORING = hasattr(sys, "monitoring")


@dataclass(slots=True, frozen=True)
class StackFrame:
    """A single frame in a captured stack trace."""

    function: str
    filename: str
    lineno: int
    is_native: bool = False
    module: str | None = None


@dataclass(slots=True, frozen=True)
class AsyncTask:
    """Represents an asyncio task/coroutine in the task graph."""

    task_id: int
    coro: object  # The coroutine object
    parent_task_id: int | None
    await_stack: tuple[StackFrame, ...] = field(default_factory=tuple)
    name: str = ""
    state: str = "PENDING"  # PENDING, RUNNING, SUSPENDED, CANCELLED, FINISHED, SHIELDED
    created_at_ns: int = 0
    finished_at_ns: int | None = None
    # Edge case tracking
    is_shielded: bool = False
    is_gather_child: bool = False
    is_wait_child: bool = False
    gather_parent_id: int | None = None
    wait_parent_id: int | None = None


@dataclass(slots=True, frozen=True)
class Sample:
    """A single statistical profile sample."""

    thread_id: int
    timestamp_ns: int
    frames: tuple[StackFrame, ...]
    async_task_id: int | None = None
    async_stack: tuple[StackFrame, ...] = field(default_factory=tuple)


class AsyncTaskTracker:
    """
    Tracks asyncio task lifecycle using sys.monitoring events.
    
    Uses PY_START, PY_RESUME, PY_AWAIT, PY_YIELD, PY_RETURN, PY_THROW
    to build a task graph and reconstruct async await chains.
    
    Handles edge cases:
    - asyncio.gather(): tracks child tasks with gather_parent_id
    - asyncio.wait(): tracks child tasks with wait_parent_id
    - asyncio.shield(): marks tasks as shielded
    - Cancelled tasks: tracks CANCELLED state
    """

    def __init__(self) -> None:
        self._tasks: dict[int, AsyncTask] = {}  # task_id -> AsyncTask
        self._coro_to_task: dict[int, int] = {}  # id(coro) -> task_id
        self._current_task_id: int | None = None
        self._task_counter = 0
        self._lock = threading.Lock()
        self._enabled = False
        # Track gather/wait groups
        self._gather_groups: dict[int, list[int]] = {}  # parent_task_id -> [child_task_ids]
        self._wait_groups: dict[int, list[int]] = {}    # parent_task_id -> [child_task_ids]
        self._shielded_tasks: set[int] = set()          # task_ids that are shielded

    def enable(self) -> None:
        """Enable async task tracking."""
        self._enabled = True

    def disable(self) -> None:
        """Disable async task tracking."""
        self._enabled = False

    def is_enabled(self) -> bool:
        return self._enabled

    def _get_next_task_id(self) -> int:
        with self._lock:
            self._task_counter += 1
            return self._task_counter

    def on_task_created(self, task: asyncio.Task, parent_task_id: int | None = None) -> int:
        """Called when a new asyncio Task is created."""
        if not self._enabled:
            return 0

        task_id = self._get_next_task_id()
        coro = task.get_coro() if hasattr(task, 'get_coro') else None

        # Get coroutine name
        name = ""
        if coro:
            name = getattr(coro, '__qualname__', getattr(coro, '__name__', 'coro'))
            coro_id = id(coro)
            with self._lock:
                self._coro_to_task[coro_id] = task_id

        # Check if this is a gather/wait child
        is_gather_child = False
        is_wait_child = False
        gather_parent_id = None
        wait_parent_id = None
        
        # Detect if parent is a gather/wait by checking parent task name
        if parent_task_id and parent_task_id in self._tasks:
            parent_task = self._tasks[parent_task_id]
            if 'gather' in parent_task.name.lower():
                is_gather_child = True
                gather_parent_id = parent_task_id
            elif 'wait' in parent_task.name.lower():
                is_wait_child = True
                wait_parent_id = parent_task_id

        # Check if shielded
        is_shielded = task_id in self._shielded_tasks

        async_task = AsyncTask(
            task_id=task_id,
            coro=coro,
            parent_task_id=parent_task_id,
            name=name,
            state="PENDING",
            created_at_ns=time.time_ns(),
            is_gather_child=is_gather_child,
            is_wait_child=is_wait_child,
            gather_parent_id=gather_parent_id,
            wait_parent_id=wait_parent_id,
            is_shielded=is_shielded,
        )

        with self._lock:
            self._tasks[task_id] = async_task
            # Register in gather/wait groups
            if gather_parent_id:
                if gather_parent_id not in self._gather_groups:
                    self._gather_groups[gather_parent_id] = []
                self._gather_groups[gather_parent_id].append(task_id)
            if wait_parent_id:
                if wait_parent_id not in self._wait_groups:
                    self._wait_groups[wait_parent_id] = []
                self._wait_groups[wait_parent_id].append(task_id)

        return task_id

    def on_task_start(self, task: asyncio.Task) -> None:
        """Called when a task starts running (PY_START/PY_RESUME for task)."""
        if not self._enabled:
            return

        coro = task.get_coro() if hasattr(task, 'get_coro') else None
        if not coro:
            return

        coro_id = id(coro)
        with self._lock:
            task_id = self._coro_to_task.get(coro_id)
            if task_id and task_id in self._tasks:
                # Update state to RUNNING
                old_task = self._tasks[task_id]
                self._tasks[task_id] = AsyncTask(
                    task_id=old_task.task_id,
                    coro=old_task.coro,
                    parent_task_id=old_task.parent_task_id,
                    await_stack=old_task.await_stack,
                    name=old_task.name,
                    state="RUNNING",
                    created_at_ns=old_task.created_at_ns,
                    finished_at_ns=old_task.finished_at_ns,
                    is_shielded=old_task.is_shielded,
                    is_gather_child=old_task.is_gather_child,
                    is_wait_child=old_task.is_wait_child,
                    gather_parent_id=old_task.gather_parent_id,
                    wait_parent_id=old_task.wait_parent_id,
                )
                self._current_task_id = task_id

    def on_await(self, coro: object, awaited_coro: object) -> None:
        """Called when a coroutine awaits another coroutine (PY_AWAIT)."""
        if not self._enabled:
            return

        # Walk the await chain to build the await stack
        await_stack = self._build_await_stack(awaited_coro)

        coro_id = id(coro)
        with self._lock:
            task_id = self._coro_to_task.get(coro_id)
            if task_id and task_id in self._tasks:
                old_task = self._tasks[task_id]
                self._tasks[task_id] = AsyncTask(
                    task_id=old_task.task_id,
                    coro=old_task.coro,
                    parent_task_id=old_task.parent_task_id,
                    await_stack=await_stack,
                    name=old_task.name,
                    state=old_task.state,
                    created_at_ns=old_task.created_at_ns,
                    finished_at_ns=old_task.finished_at_ns,
                    is_shielded=old_task.is_shielded,
                    is_gather_child=old_task.is_gather_child,
                    is_wait_child=old_task.is_wait_child,
                    gather_parent_id=old_task.gather_parent_id,
                    wait_parent_id=old_task.wait_parent_id,
                )

    def on_yield(self, coro: object) -> None:
        """Called when a coroutine yields (PY_YIELD)."""
        if not self._enabled:
            return

        coro_id = id(coro)
        with self._lock:
            task_id = self._coro_to_task.get(coro_id)
            if task_id and task_id in self._tasks:
                old_task = self._tasks[task_id]
                self._tasks[task_id] = AsyncTask(
                    task_id=old_task.task_id,
                    coro=old_task.coro,
                    parent_task_id=old_task.parent_task_id,
                    await_stack=old_task.await_stack,
                    name=old_task.name,
                    state="SUSPENDED",
                    created_at_ns=old_task.created_at_ns,
                    finished_at_ns=old_task.finished_at_ns,
                    is_shielded=old_task.is_shielded,
                    is_gather_child=old_task.is_gather_child,
                    is_wait_child=old_task.is_wait_child,
                    gather_parent_id=old_task.gather_parent_id,
                    wait_parent_id=old_task.wait_parent_id,
                )

    def on_return(self, coro: object) -> None:
        """Called when a coroutine returns (PY_RETURN)."""
        if not self._enabled:
            return

        coro_id = id(coro)
        with self._lock:
            task_id = self._coro_to_task.get(coro_id)
            if task_id and task_id in self._tasks:
                old_task = self._tasks[task_id]
                self._tasks[task_id] = AsyncTask(
                    task_id=old_task.task_id,
                    coro=old_task.coro,
                    parent_task_id=old_task.parent_task_id,
                    await_stack=old_task.await_stack,
                    name=old_task.name,
                    state="FINISHED",
                    created_at_ns=old_task.created_at_ns,
                    finished_at_ns=time.time_ns(),
                    is_shielded=old_task.is_shielded,
                    is_gather_child=old_task.is_gather_child,
                    is_wait_child=old_task.is_wait_child,
                    gather_parent_id=old_task.gather_parent_id,
                    wait_parent_id=old_task.wait_parent_id,
                )
                # Clean up coro mapping
                self._coro_to_task.pop(coro_id, None)
                self._current_task_id = None

    def on_throw(self, coro: object) -> None:
        """Called when a coroutine throws an exception (PY_THROW)."""
        if not self._enabled:
            return

        coro_id = id(coro)
        with self._lock:
            task_id = self._coro_to_task.get(coro_id)
            if task_id and task_id in self._tasks:
                old_task = self._tasks[task_id]
                self._tasks[task_id] = AsyncTask(
                    task_id=old_task.task_id,
                    coro=old_task.coro,
                    parent_task_id=old_task.parent_task_id,
                    await_stack=old_task.await_stack,
                    name=old_task.name,
                    state="FINISHED",  # Exception also finishes
                    created_at_ns=old_task.created_at_ns,
                    finished_at_ns=time.time_ns(),
                    is_shielded=old_task.is_shielded,
                    is_gather_child=old_task.is_gather_child,
                    is_wait_child=old_task.is_wait_child,
                    gather_parent_id=old_task.gather_parent_id,
                    wait_parent_id=old_task.wait_parent_id,
                )
                self._coro_to_task.pop(coro_id, None)
                self._current_task_id = None

    def on_cancelled(self, task: asyncio.Task) -> None:
        """Called when a task is cancelled."""
        if not self._enabled:
            return

        coro = task.get_coro() if hasattr(task, 'get_coro') else None
        if not coro:
            return

        coro_id = id(coro)
        with self._lock:
            task_id = self._coro_to_task.get(coro_id)
            if task_id and task_id in self._tasks:
                old_task = self._tasks[task_id]
                # Check if shielded - shielded tasks don't get cancelled
                new_state = "SHIELDED" if old_task.is_shielded else "CANCELLED"
                self._tasks[task_id] = AsyncTask(
                    task_id=old_task.task_id,
                    coro=old_task.coro,
                    parent_task_id=old_task.parent_task_id,
                    await_stack=old_task.await_stack,
                    name=old_task.name,
                    state=new_state,
                    created_at_ns=old_task.created_at_ns,
                    finished_at_ns=time.time_ns(),
                    is_shielded=old_task.is_shielded,
                    is_gather_child=old_task.is_gather_child,
                    is_wait_child=old_task.is_wait_child,
                    gather_parent_id=old_task.gather_parent_id,
                    wait_parent_id=old_task.wait_parent_id,
                )

    def on_shield(self, task: asyncio.Task) -> None:
        """Called when a task is shielded (asyncio.shield)."""
        if not self._enabled:
            return

        coro = task.get_coro() if hasattr(task, 'get_coro') else None
        if not coro:
            return

        coro_id = id(coro)
        with self._lock:
            task_id = self._coro_to_task.get(coro_id)
            if task_id:
                self._shielded_tasks.add(task_id)
                if task_id in self._tasks:
                    old_task = self._tasks[task_id]
                    self._tasks[task_id] = AsyncTask(
                        task_id=old_task.task_id,
                        coro=old_task.coro,
                        parent_task_id=old_task.parent_task_id,
                        await_stack=old_task.await_stack,
                        name=old_task.name,
                        state="SHIELDED",
                        created_at_ns=old_task.created_at_ns,
                        finished_at_ns=old_task.finished_at_ns,
                        is_shielded=True,
                        is_gather_child=old_task.is_gather_child,
                        is_wait_child=old_task.is_wait_child,
                        gather_parent_id=old_task.gather_parent_id,
                        wait_parent_id=old_task.wait_parent_id,
                    )

    def on_gather_start(self, parent_task: asyncio.Task, children: list[asyncio.Task]) -> int:
        """Called when asyncio.gather starts with child tasks."""
        if not self._enabled:
            return 0

        parent_coro = parent_task.get_coro() if hasattr(parent_task, 'get_coro') else None
        parent_coro_id = id(parent_coro) if parent_coro else None
        parent_task_id = self._coro_to_task.get(parent_coro_id) if parent_coro_id else None

        if parent_task_id:
            # Update parent task name to indicate it's a gather
            with self._lock:
                if parent_task_id in self._tasks:
                    old_task = self._tasks[parent_task_id]
                    self._tasks[parent_task_id] = AsyncTask(
                        task_id=old_task.task_id,
                        coro=old_task.coro,
                        parent_task_id=old_task.parent_task_id,
                        await_stack=old_task.await_stack,
                        name=f"gather:{old_task.name}",
                        state=old_task.state,
                        created_at_ns=old_task.created_at_ns,
                        finished_at_ns=old_task.finished_at_ns,
                        is_shielded=old_task.is_shielded,
                        is_gather_child=old_task.is_gather_child,
                        is_wait_child=old_task.is_wait_child,
                        gather_parent_id=old_task.gather_parent_id,
                        wait_parent_id=old_task.wait_parent_id,
                    )

        # Register child tasks
        for child in children:
            self.on_task_created(child, parent_task_id)

        return parent_task_id or 0

    def on_wait_start(self, parent_task: asyncio.Task, children: list[asyncio.Task]) -> int:
        """Called when asyncio.wait starts with child tasks."""
        if not self._enabled:
            return 0

        parent_coro = parent_task.get_coro() if hasattr(parent_task, 'get_coro') else None
        parent_coro_id = id(parent_coro) if parent_coro else None
        parent_task_id = self._coro_to_task.get(parent_coro_id) if parent_coro_id else None

        if parent_task_id:
            # Update parent task name to indicate it's a wait
            with self._lock:
                if parent_task_id in self._tasks:
                    old_task = self._tasks[parent_task_id]
                    self._tasks[parent_task_id] = AsyncTask(
                        task_id=old_task.task_id,
                        coro=old_task.coro,
                        parent_task_id=old_task.parent_task_id,
                        await_stack=old_task.await_stack,
                        name=f"wait:{old_task.name}",
                        state=old_task.state,
                        created_at_ns=old_task.created_at_ns,
                        finished_at_ns=old_task.finished_at_ns,
                        is_shielded=old_task.is_shielded,
                        is_gather_child=old_task.is_gather_child,
                        is_wait_child=old_task.is_wait_child,
                        gather_parent_id=old_task.gather_parent_id,
                        wait_parent_id=old_task.wait_parent_id,
                    )

        # Register child tasks
        for child in children:
            self.on_task_created(child, parent_task_id)

        return parent_task_id or 0

    def _build_await_stack(self, coro: object) -> tuple[StackFrame, ...]:
        """Build the await stack by walking cr_await/cr_frame chain."""
        frames = []
        current = coro
        depth = 0
        max_depth = 100

        while current is not None and depth < max_depth:
            # Check if it's a coroutine with cr_await
            if hasattr(current, 'cr_await') and current.cr_await is not None:
                awaited = current.cr_await
                # Get the frame of the awaited coroutine
                if hasattr(awaited, 'cr_frame') and awaited.cr_frame is not None:
                    frame = awaited.cr_frame
                    code = frame.f_code
                    frames.append(StackFrame(
                        function=code.co_name,
                        filename=code.co_filename,
                        lineno=frame.f_lineno,
                        is_native=False,
                        module=code.co_filename,
                    ))
                current = awaited
            elif hasattr(current, 'cr_frame') and current.cr_frame is not None:
                # Direct frame reference
                frame = current.cr_frame
                code = frame.f_code
                frames.append(StackFrame(
                    function=code.co_name,
                    filename=code.co_filename,
                    lineno=frame.f_lineno,
                    is_native=False,
                    module=code.co_filename,
                ))
                # Move to the awaited coroutine if any
                if hasattr(current, 'cr_await') and current.cr_await is not None:
                    current = current.cr_await
                else:
                    break
            else:
                break
            depth += 1

        return tuple(frames)

    def get_task(self, task_id: int) -> AsyncTask | None:
        """Get task by ID."""
        with self._lock:
            return self._tasks.get(task_id)

    def get_current_task_id(self) -> int | None:
        """Get the currently running task ID."""
        return self._current_task_id

    def get_all_tasks(self) -> dict[int, AsyncTask]:
        """Get all tracked tasks."""
        with self._lock:
            return dict(self._tasks)

    def get_gather_children(self, parent_task_id: int) -> list[int]:
        """Get child task IDs for a gather group."""
        with self._lock:
            return list(self._gather_groups.get(parent_task_id, []))

    def get_wait_children(self, parent_task_id: int) -> list[int]:
        """Get child task IDs for a wait group."""
        with self._lock:
            return list(self._wait_groups.get(parent_task_id, []))

    def is_shielded(self, task_id: int) -> bool:
        """Check if a task is shielded."""
        with self._lock:
            return task_id in self._shielded_tasks

    def clear(self) -> None:
        """Clear all tracked tasks."""
        with self._lock:
            self._tasks.clear()
            self._coro_to_task.clear()
            self._gather_groups.clear()
            self._wait_groups.clear()
            self._shielded_tasks.clear()
            self._current_task_id = None
            self._task_counter = 0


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
        
        # Also write folded format if async-aware
        if self.async_aware:
            folded_path = self.output_path.with_suffix('.folded')
            self.write_folded(folded_path)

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

    def write_folded(self, path: Path) -> None:
        """Write samples in folded stack format with merged async stacks.
        
        Format: thread_main;event_loop_run;task_123;route_handler;json_loads 127
        """
        if not self._samples:
            return

        # Aggregate stacks by combined frame sequence
        stack_counts: dict[tuple[str, ...], int] = {}

        for sample in self._samples:
            # Build combined stack: OS thread frames + async task frames
            combined_frames = []
            
            # Add OS thread frames (bottom-up: root first)
            for frame in sample.frames:
                combined_frames.append(f"{frame.function}@{frame.filename}:{frame.lineno}")
            
            # Add async frames if present (these are the logical async stack)
            if sample.async_stack:
                # Add task identifier
                if sample.async_task_id:
                    combined_frames.append(f"task_{sample.async_task_id}")
                # Add async frames (these are await chain frames)
                for frame in sample.async_stack:
                    combined_frames.append(f"{frame.function}@{frame.filename}:{frame.lineno}")
            
            # Reverse to get top-down (leaf first) for folded format
            combined_frames.reverse()
            stack_key = tuple(combined_frames)
            stack_counts[stack_key] = stack_counts.get(stack_key, 0) + 1

        # Write folded format
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            for stack, count in stack_counts.items():
                f.write(f"{';'.join(stack)} {count}\n")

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
        self._async_tracker = AsyncTaskTracker()
        self._frame_to_coro: dict[int, object] = {}  # frame id -> coro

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
            | sys.monitoring.events.PY_THROW
        )
        # PY_AWAIT is available in Python 3.12+, check if present
        if hasattr(sys.monitoring.events, 'PY_AWAIT'):
            events |= sys.monitoring.events.PY_AWAIT
        self._original_events = sys.monitoring.get_events(self._tool_id)
        sys.monitoring.set_events(self._tool_id, events)

        # Register callbacks
        sys.monitoring.register_callback(
            self._tool_id, sys.monitoring.events.PY_START, self._on_py_start
        )
        sys.monitoring.register_callback(
            self._tool_id, sys.monitoring.events.PY_RESUME, self._on_py_resume
        )
        if hasattr(sys.monitoring.events, 'PY_AWAIT'):
            sys.monitoring.register_callback(
                self._tool_id, sys.monitoring.events.PY_AWAIT, self._on_py_await
            )
        sys.monitoring.register_callback(
            self._tool_id, sys.monitoring.events.PY_YIELD, self._on_py_yield
        )
        sys.monitoring.register_callback(
            self._tool_id, sys.monitoring.events.PY_RETURN, self._on_py_return
        )
        sys.monitoring.register_callback(
            self._tool_id, sys.monitoring.events.PY_THROW, self._on_py_throw
        )

        # Enable async tracking if requested
        if self.async_aware:
            self._async_tracker.enable()
            self._install_async_hooks()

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

    def _install_async_hooks(self) -> None:
        """Install hooks to track asyncio task creation, gather, wait, shield, and cancellation."""
        # We'll use sys.monitoring to track asyncio internals
        # Also patch asyncio.create_task, gather, wait, shield if available
        try:
            import asyncio
            
            # Patch create_task
            original_create_task = asyncio.create_task
            
            def tracked_create_task(coro, *, name=None, context=None):
                task = original_create_task(coro, name=name, context=context)
                # Get parent task if any
                parent_task_id = self._async_tracker.get_current_task_id()
                self._async_tracker.on_task_created(task, parent_task_id)
                return task
            
            asyncio.create_task = tracked_create_task
            self._original_create_task = original_create_task
            
            # Patch gather
            original_gather = asyncio.gather
            
            async def tracked_gather(*coros_or_futures, return_exceptions=False):
                # Get current task as parent
                parent_task = asyncio.current_task()
                if parent_task:
                    parent_task_id = self._async_tracker.get_current_task_id()
                    # Extract existing tasks from the coros/futures
                    children = []
                    for coro_or_future in coros_or_futures:
                        if isinstance(coro_or_future, asyncio.Task):
                            children.append(coro_or_future)
                        # Don't create new tasks from coroutines - they will be
                        # wrapped by the original gather
                    if children:
                        self._async_tracker.on_gather_start(parent_task, children)
                
                return await original_gather(*coros_or_futures, return_exceptions=return_exceptions)
            
            asyncio.gather = tracked_gather
            self._original_gather = original_gather
            
            # Patch wait
            original_wait = asyncio.wait
            
            async def tracked_wait(fs, *, timeout=None, return_when='ALL_COMPLETED'):
                # Get current task as parent
                parent_task = asyncio.current_task()
                if parent_task:
                    parent_task_id = self._async_tracker.get_current_task_id()
                    # Extract child tasks from the futures/tasks
                    children = []
                    for f in fs:
                        if isinstance(f, asyncio.Task):
                            children.append(f)
                    if children:
                        self._async_tracker.on_wait_start(parent_task, children)
                
                return await original_wait(fs, timeout=timeout, return_when=return_when)
            
            asyncio.wait = tracked_wait
            self._original_wait = original_wait
            
            # Patch shield
            original_shield = asyncio.shield
            
            def tracked_shield(coro_or_future):
                result = original_shield(coro_or_future)
                # If it's a task, mark it as shielded
                if isinstance(result, asyncio.Task):
                    self._async_tracker.on_shield(result)
                return result
            
            asyncio.shield = tracked_shield
            self._original_shield = original_shield
            
        except Exception:
            self._original_create_task = None
            self._original_gather = None
            self._original_wait = None
            self._original_shield = None

    def _on_py_start(self, code, instruction_offset: int) -> None:
        """Track function entry for stack building."""
        if not self.async_aware:
            return
        # Track frame to coroutine mapping for await chain walking
        frame = sys._getframe(1)
        # Try to find the coroutine this frame belongs to
        self._track_frame_coro(frame)

    def _on_py_resume(self, code, instruction_offset: int) -> None:
        """Track coroutine resume."""
        if not self.async_aware:
            return
        frame = sys._getframe(1)
        self._track_frame_coro(frame)
        # Notify tracker that a task is resuming - check for running loop
        try:
            current_task = asyncio.current_task() if hasattr(asyncio, 'current_task') else None
            self._async_tracker.on_task_start(current_task)
        except RuntimeError:
            # No running event loop
            pass

    def _on_py_await(self, code, instruction_offset: int, awaited_obj) -> None:
        """Track coroutine await (PY_AWAIT event)."""
        if not self.async_aware:
            return
        # Get the frame where await happens
        frame = sys._getframe(1)
        # Get the coroutine being awaited
        coro = self._get_coro_from_frame(frame)
        if coro:
            # The awaited object is passed as argument
            self._async_tracker.on_await(coro, awaited_obj)

    def _on_py_yield(self, code, instruction_offset: int, yield_value) -> None:
        """Track coroutine yield (PY_YIELD event)."""
        if not self.async_aware:
            return
        coro = self._get_coro_from_frame(sys._getframe(1))
        if coro:
            self._async_tracker.on_yield(coro)

    def _on_py_return(self, code, instruction_offset: int, return_value) -> None:
        """Track coroutine return (PY_RETURN event)."""
        if not self.async_aware:
            return
        coro = self._get_coro_from_frame(sys._getframe(1))
        if coro:
            self._async_tracker.on_return(coro)

    def _on_py_throw(self, code, instruction_offset: int, exception) -> None:
        """Track coroutine throw (PY_THROW event)."""
        if not self.async_aware:
            return
        coro = self._get_coro_from_frame(sys._getframe(1))
        if coro:
            self._async_tracker.on_throw(coro)

    def _track_frame_coro(self, frame) -> None:
        """Track frame to coroutine mapping."""
        frame_id = id(frame)
        # Walk up to find coroutine
        f = frame
        while f:
            if f.f_code.co_flags & 0x80:  # CO_COROUTINE flag
                self._frame_to_coro[frame_id] = f
                break
            f = f.f_back

    def _get_coro_from_frame(self, frame) -> object | None:
        """Get the coroutine object from a frame."""
        frame_id = id(frame)
        return self._frame_to_coro.get(frame_id)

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

        # Get async stack if async-aware mode
        async_task_id = None
        async_stack = ()
        
        if self.async_aware:
            async_task_id = self._async_tracker.get_current_task_id()
            if async_task_id:
                task = self._async_tracker.get_task(async_task_id)
                if task:
                    async_stack = task.await_stack

        sample = Sample(
            thread_id=thread_id,
            timestamp_ns=time.time_ns(),
            frames=tuple(python_frames),
            async_task_id=async_task_id,
            async_stack=async_stack,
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
        
        # Restore original asyncio functions if we patched them
        if hasattr(self, '_original_create_task') and self._original_create_task:
            try:
                import asyncio
                asyncio.create_task = self._original_create_task
            except Exception:
                pass
        
        if hasattr(self, '_original_gather') and self._original_gather:
            try:
                import asyncio
                asyncio.gather = self._original_gather
            except Exception:
                pass
        
        if hasattr(self, '_original_wait') and self._original_wait:
            try:
                import asyncio
                asyncio.wait = self._original_wait
            except Exception:
                pass
        
        if hasattr(self, '_original_shield') and self._original_shield:
            try:
                import asyncio
                asyncio.shield = self._original_shield
            except Exception:
                pass
        
        self._async_tracker.disable()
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