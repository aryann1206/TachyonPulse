"""
CLI for the sampler — PID attachment and sampling.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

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
    )

    try:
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