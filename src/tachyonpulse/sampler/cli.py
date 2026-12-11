"""
CLI for the sampler — PID attachment and sampling.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from tachyonpulse.sampler.core import Sampler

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
        typer.Option("--output", "-o", help="Output file for raw samples"),
    ] = Path("profile.samples"),
    frequency: Annotated[
        int,
        typer.Option("--frequency", "-f", help="Sampling frequency in Hz"),
    ] = 1000,
    async_aware: Annotated[
        bool,
        typer.Option("--async-aware", help="Enable async-aware stack walking"),
    ] = False,
) -> None:
    """
    Attach to a running Python process and collect statistical profile samples.

    Uses Python 3.15's Tachyon profiler for near-zero overhead sampling.
    """
    console.print(f"[bold]Attaching to PID {pid}[/bold] at {frequency} Hz for {duration}s")
    if async_aware:
        console.print("[cyan]Async-aware mode enabled[/cyan]")

    sampler = Sampler(
        pid=pid,
        frequency_hz=frequency,
        async_aware=async_aware,
        duration_sec=duration,
    )

    try:
        with sampler:
            samples = sampler.stop()
        console.print(f"[green]Collected {len(samples)} samples[/green]")
        console.print(f"Writing to {output}... (not yet implemented)")
    except NotImplementedError as e:
        console.print(f"[red]Not implemented:[/red] {e}")
        raise typer.Exit(1)
    except PermissionError:
        console.print("[red]Permission denied.[/red] Try running with sudo or check ptrace_scope.")
        raise typer.Exit(1)
    except ProcessLookupError:
        console.print(f"[red]Process {pid} not found.[/red]")
        raise typer.Exit(1)
