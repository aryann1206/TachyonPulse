"""
CLI for the detector — event-loop blocker detection.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from tachyonpulse.detector.core import BlockerDetector

console = Console(stderr=True)

app = typer.Typer(
    name="detect",
    help="Detect event-loop blocking coroutines",
    no_args_is_help=True,
    rich_markup_mode="rich",
)


@app.command()
def detect(
    pid: Annotated[int, typer.Argument(help="Target process ID (PID)")],
    threshold: Annotated[
        float,
        typer.Option("--threshold-ms", "-t", help="Blocking threshold in milliseconds"),
    ] = 20.0,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output JSONL file for blocker events"),
    ] = None,
    duration: Annotated[
        float, typer.Option("--duration", "-d", help="Detection duration in seconds")
    ] = 30.0,
) -> None:
    """
    Attach to a running Python process and detect event-loop blockers.

    Uses sys.monitoring to track coroutine execution time.
    """
    console.print(f"[bold]Detecting blockers in PID {pid}[/bold]")
    console.print(f"Threshold: {threshold}ms, Duration: {duration}s")

    detector = BlockerDetector(threshold_ms=threshold)

    try:
        # TODO: Implement actual sys.monitoring attachment
        console.print("[red]Not yet implemented: sys.monitoring attachment[/red]")
        raise typer.Exit(1)
    except NotImplementedError as e:
        console.print(f"[red]Not implemented:[/red] {e}")
        raise typer.Exit(1)
    except PermissionError:
        console.print("[red]Permission denied.[/red] Try running with sudo.")
        raise typer.Exit(1)
    except ProcessLookupError:
        console.print(f"[red]Process {pid} not found.[/red]")
        raise typer.Exit(1)
    finally:
        events = detector.get_events()
        if events:
            console.print(f"[yellow]Detected {len(events)} blocker events[/yellow]")
            if output:

                output.write_text(detector.to_jsonl())
                console.print(f"[green]Events written to {output}[/green]")
        else:
            console.print("[green]No blockers detected[/green]")
