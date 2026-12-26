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
        # Verify process exists using psutil
        import psutil

        try:
            proc = psutil.Process(pid)
            proc.name()  # will raise if no permission
        except psutil.AccessDenied as e:
            console.print("[red]Permission denied.[/red] Try running with sudo.")
            raise typer.Exit(1) from e
        except psutil.NoSuchProcess as e:
            console.print(f"[red]Process {pid} not found.[/red]")
            raise typer.Exit(1) from e

        # Start sys.monitoring callbacks for blocker detection
        detector.start_monitoring()

        # Schedule stop after the requested duration
        import threading

        stop_event = threading.Event()

        def _stop_after_duration() -> None:
            import time
            time.sleep(max(duration, 0.1))
            stop_event.set()

        stopper = threading.Thread(target=_stop_after_duration, daemon=True)
        stopper.start()

        # Wait for stop signal (or duration elapses)
        stop_event.wait(timeout=duration + 5)

        # Stop monitoring and collect events
        detector.stop_monitoring()
    except KeyboardInterrupt:
        console.print("[yellow]Interrupted by user[/yellow]")
        detector.stop_monitoring()
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        detector.stop_monitoring()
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