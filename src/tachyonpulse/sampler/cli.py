"""
CLI for the sampler — PID attachment and sampling.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)

from tachyonpulse.sampler.core import (
    BaseSampler,
    PermissionError,
    create_sampler,
)

console = Console(stderr=True)

app = typer.Typer(
    name="attach",
    help="Attach to a running Python PID and capture stack samples",
    no_args_is_help=True,
    rich_markup_mode="rich",
)


class SamplingProgress:
    """Progress tracker for sampling with live updates."""

    def __init__(self, duration_sec: float, frequency_hz: int):
        self.duration_sec = duration_sec
        self.frequency_hz = frequency_hz
        self.expected_samples = int(duration_sec * frequency_hz)
        self._samples_collected = 0
        self._lock = threading.Lock()
        self._start_time = time.monotonic()
        self._progress: Progress | None = None
        self._task_id: int | None = None

    def increment(self, count: int = 1) -> None:
        """Increment the sample counter."""
        with self._lock:
            self._samples_collected += count

    @property
    def samples_collected(self) -> int:
        with self._lock:
            return self._samples_collected

    @property
    def elapsed_sec(self) -> float:
        return time.monotonic() - self._start_time

    def start_progress(self) -> None:
        """Start the progress bar."""
        self._progress = Progress(
            SpinnerColumn(),
            TextColumn("[bold blue]{task.description}"),
            BarColumn(),
            TextColumn("[cyan]{task.completed}/{task.total}"),
            TextColumn("samples"),
            TimeElapsedColumn(),
            TimeRemainingColumn(),
            console=console,
            transient=True,
        )
        self._progress.start()
        self._task_id = self._progress.add_task(
            f"Sampling at {self.frequency_hz} Hz",
            total=self.expected_samples,
        )

    def update_progress(self) -> None:
        """Update the progress bar."""
        if self._progress and self._task_id is not None:
            elapsed = self.elapsed_sec
            if elapsed >= self.duration_sec:
                # Cap at total
                self._progress.update(self._task_id, completed=self.expected_samples)
            else:
                self._progress.update(self._task_id, completed=self.samples_collected)

    def stop_progress(self) -> None:
        """Stop the progress bar."""
        if self._progress:
            self._progress.stop()
            self._progress = None


def _run_sampling_with_progress(
    sampler: BaseSampler,
    duration_sec: float,
    frequency_hz: int,
) -> list:
    """Run sampling with a progress bar."""
    progress = SamplingProgress(duration_sec, frequency_hz)
    progress.start_progress()

    # Patch the sampler to track samples
    original_append = None

    def track_samples(sample_list, sample):
        sample_list.append(sample)
        progress.increment()

    # Start sampler
    sampler.start()

    try:
        # Run progress updates in a loop
        while sampler._running and progress.elapsed_sec < duration_sec:
            progress.update_progress()
            time.sleep(0.1)

        # Wait for sampler to finish
        if hasattr(sampler, '_sampling_thread') and sampler._sampling_thread:
            sampler._sampling_thread.join(timeout=2.0)

        samples = sampler.stop()
        progress.update_progress()
        time.sleep(0.2)  # Let final update show

        return samples
    finally:
        progress.stop_progress()


@app.command()
def attach(
    pid: Annotated[int, typer.Argument(help="Target process ID (PID)")],
    duration: Annotated[
        float, typer.Option("--duration", "-d", help="Sampling duration in seconds")
    ] = 30.0,
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="Output file for raw samples (speedscope JSON)"),
    ] = Path("profile.speedscope.json"),
    frequency: Annotated[
        int,
        typer.Option("--frequency", "-f", help="Sampling frequency in Hz", min=1, max=10000),
    ] = 1000,
    async_aware: Annotated[
        bool,
        typer.Option("--async-aware", help="Enable async-aware stack walking"),
    ] = False,
    force_monitoring: Annotated[
        bool,
        typer.Option(
            "--force-monitoring",
            help="Force use of sys.monitoring fallback (for testing)",
        ),
    ] = False,
    max_samples: Annotated[
        int,
        typer.Option("--max-samples", help="Maximum samples to keep in memory (ring buffer)"),
    ] = 100000,
    progress: Annotated[
        bool,
        typer.Option("--progress/--no-progress", help="Show progress bar during sampling"),
    ] = True,
) -> None:
    """
    Attach to a running Python process and collect statistical profile samples.

    Uses Python 3.15's Tachyon profiler (PEP 799) for near-zero overhead sampling
    when available. Falls back to sys.monitoring on earlier Python versions.

    Examples:
        tachyonpulse attach 1234 --duration 10 --output profile.json
        tachyonpulse attach 1234 -d 30 -f 1000 --async-aware
    """
    console.print(f"[bold]Attaching to PID {pid}[/bold] at {frequency} Hz for {duration}s")
    console.print(f"[cyan]Output:[/cyan] {output}")
    if async_aware:
        console.print("[cyan]Async-aware mode enabled[/cyan]")
    if force_monitoring:
        console.print("[yellow]Forcing sys.monitoring fallback[/yellow]")

    sampler = create_sampler(
        pid=pid,
        frequency_hz=frequency,
        async_aware=async_aware,
        duration_sec=duration,
        output_path=output,
        force_monitoring=force_monitoring,
        max_samples=max_samples,
    )

    try:
        if progress and duration > 1:
            # Use progress bar for longer runs
            samples = _run_sampling_with_progress(sampler, duration, frequency)
        else:
            # Simple mode for short runs
            with sampler:
                samples = sampler.stop()

        console.print(f"[green]Collected {len(samples)} samples[/green]")
        console.print(f"[green]Written to {output}[/green]")
    except PermissionError as e:
        console.print(f"[red]Permission denied:[/red] {e}")
        if e.suggestion:
            console.print(f"[yellow]Suggestion:[/yellow] {e.suggestion}")
        raise typer.Exit(1)
    except ProcessLookupError:
        console.print(f"[red]Process {pid} not found.[/red]")
        raise typer.Exit(1)
    except RuntimeError as e:
        console.print(f"[red]Runtime error:[/red] {e}")
        raise typer.Exit(1)
    except NotImplementedError as e:
        console.print(f"[red]Not implemented:[/red] {e}")
        raise typer.Exit(1)


@app.command()
def test(
    script: Annotated[str, typer.Argument(help="Python script to run and profile")],
    duration: Annotated[
        float, typer.Option("--duration", "-d", help="Sampling duration in seconds")
    ] = 5.0,
    output: Annotated[
        Path,
        typer.Option("--output", "-o", help="Output file for raw samples"),
    ] = Path("test_profile.speedscope.json"),
    frequency: Annotated[
        int,
        typer.Option("--frequency", "-f", help="Sampling frequency in Hz"),
    ] = 1000,
) -> None:
    """
    Run a Python script and profile it (self-profiling test mode).

    This uses sys.monitoring to profile the current process.
    Useful for testing the sampler without external PID attachment.
    """
    import subprocess
    import sys

    console.print(f"[bold]Running script:[/bold] {script}")
    console.print(f"[cyan]Duration:[/cyan] {duration}s, [cyan]Frequency:[/cyan] {frequency} Hz")

    # Run the script with profiling enabled
    env = {**os.environ, "TACHYONPULSE_TEST_MODE": "1"}
    cmd = [
        sys.executable,
        "-c",
        f"""
import sys
import os
from pathlib import Path
sys.path.insert(0, r"{Path.cwd()}")
from tachyonpulse.sampler.core import create_sampler
import threading
import time

# Start sampler in background
sampler = create_sampler(
    pid=os.getpid(),
    frequency_hz={frequency},
    duration_sec={duration},
    output_path=Path(r"{output}"),
    force_monitoring=True,
)

with sampler:
    # Run the target script
    exec(open(r"{script}").read())
    time.sleep({duration + 0.5})  # Allow sampling to complete
""",
    ]

    try:
        result = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=duration + 10)
        if result.returncode != 0:
            console.print(f"[red]Script failed:[/red] {result.stderr}")
            raise typer.Exit(1)
        console.print(f"[green]Profile written to {output}[/green]")
    except subprocess.TimeoutExpired:
        console.print("[red]Script timed out[/red]")
        raise typer.Exit(1)
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        raise typer.Exit(1)


if __name__ == "__main__":
    import os
    app()