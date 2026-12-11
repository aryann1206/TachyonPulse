"""
CLI for the watcher — health monitoring and auto-dump.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from tachyonpulse.watcher.core import ProcessWatcher, WatchConfig

console = Console(stderr=True)

app = typer.Typer(
    name="watch",
    help="Watch process health and auto-dump on failure",
    no_args_is_help=True,
    rich_markup_mode="rich",
)


@app.command()
def watch(
    pid: Annotated[int, typer.Argument(help="Target process ID (PID)")],
    health_url: Annotated[str, typer.Argument(help="Health check URL")],
    output_dir: Annotated[
        Path, typer.Option("--output-dir", "-o", help="Directory for dump files")
    ] = Path("./dumps"),
    timeout: Annotated[
        float, typer.Option("--timeout", "-t", help="Health check timeout in seconds")
    ] = 5.0,
    interval: Annotated[
        float, typer.Option("--interval", "-i", help="Health check interval in seconds")
    ] = 10.0,
    sample_duration: Annotated[
        float, typer.Option("--sample-duration", help="Dump sample duration in seconds")
    ] = 2.0,
    frequency: Annotated[
        int, typer.Option("--frequency", "-f", help="Dump sampling frequency in Hz")
    ] = 5000,
) -> None:
    """
    Watch a process and automatically capture dumps on health check failure.
    """
    console.print(f"[bold]Watching PID {pid}[/bold]")
    console.print(f"Health check: {health_url} (timeout: {timeout}s, interval: {interval}s)")
    console.print(f"Output directory: {output_dir}")

    config = WatchConfig(
        pid=pid,
        health_url=health_url,
        timeout_sec=timeout,
        interval_sec=interval,
        output_dir=output_dir,
        sample_duration_sec=sample_duration,
        sample_frequency_hz=frequency,
    )

    watcher = ProcessWatcher(config)

    try:
        watcher.start()
    except NotImplementedError as e:
        console.print(f"[red]Not implemented:[/red] {e}")
        raise typer.Exit(1)
    except KeyboardInterrupt:
        console.print("\n[yellow]Stopping watcher...[/yellow]")
        watcher.stop()
