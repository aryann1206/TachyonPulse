"""
Main CLI entry point for TachyonPulse.

Provides top-level command grouping and shared configuration.
"""

import sys
from typing import Annotated

import typer
from rich.console import Console
from rich.panel import Panel
from rich.traceback import install as install_rich_traceback

from tachyonpulse import __version__

install_rich_traceback(show_locals=True, suppress=[typer])
console = Console(stderr=True)

app = typer.Typer(
    name="tachyonpulse",
    help="Zero-overhead production async & thread profiler for Python 3.15+",
    add_completion=False,
    no_args_is_help=True,
    rich_markup_mode="rich",
    context_settings={"help_option_names": ["-h", "--help"]},
)


def version_callback(value: bool) -> None:
    if value:
        console.print(f"[bold]TachyonPulse[/bold] version [cyan]{__version__}[/cyan]")
        raise typer.Exit()


def _print_banner() -> None:
    """Print a nice banner on startup."""
    banner = (
        "[bold cyan]TachyonPulse[/bold cyan] [dim]v{version}[/dim]\n"
        "[dim]Zero-overhead production async & thread profiler[/dim]\n"
        "[dim]Python 3.15+ Tachyon Profiler (PEP 799) + Frame Pointers (PEP 831)[/dim]"
    ).format(version=__version__)
    console.print(Panel(banner, border_style="cyan", padding=(0, 1)))


@app.callback(invoke_without_command=True)
def main(
    ctx: typer.Context,
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            "-V",
            callback=version_callback,
            is_eager=True,
            help="Show version and exit",
        ),
    ] = False,
    verbose: Annotated[
        int,
        typer.Option(
            "--verbose",
            "-v",
            count=True,
            help="Increase verbosity (repeat for more)",
        ),
    ] = 0,
    banner: Annotated[
        bool,
        typer.Option("--banner/--no-banner", help="Show startup banner"),
    ] = True,
) -> None:
    """
    TachyonPulse — Attach to running Python processes and profile them
    with near-zero overhead using Python 3.15's Tachyon profiler.

    [bold]Commands:[/bold]
      [cyan]attach[/cyan]    Attach to PID and sample stacks
      [cyan]detect[/cyan]    Detect event-loop blockers
      [cyan]compile[/cyan]   Parse, fold, and diff profiles
      [cyan]serve[/cyan]     Start live dashboard server
      [cyan]watch[/cyan]     Watch process health and auto-dump
      [cyan]analyze[/cyan]   Analyze hung-process dumps

    [bold]Examples:[/bold]
      [dim]# Sample a process for 30 seconds at 1000 Hz[/dim]
      tachyonpulse attach 12345 -d 30 -o profile.json

      [dim]# Detect event-loop blockers[/dim]
      tachyonpulse detect 12345 --threshold-ms 20

      [dim]# Start live dashboard[/dim]
      tachyonpulse serve --profile profile.folded

      [dim]# Compare two profiles[/dim]
      tachyonpulse compile diff baseline.folded current.folded

    [bold]Quick Start:[/bold]
      1. Find your target PID: [cyan]pgrep -f "uvicorn.*app"[/cyan]
      2. Profile it: [cyan]tachyonpulse attach <PID> --duration 30[/cyan]
      3. View results: [cyan]tachyonpulse serve --profile profile.folded[/cyan]
    """
    if banner and ctx.invoked_subcommand is None:
        _print_banner()
    # Verbosity handling can be added here if needed
    _ = verbose


# Import subcommands to register them
from tachyonpulse.analyzer.cli import app as analyzer_app  # noqa: E402
from tachyonpulse.compiler.cli import app as compiler_app  # noqa: E402
from tachyonpulse.dashboard.server import app as dashboard_app  # noqa: E402
from tachyonpulse.detector.cli import app as detector_app  # noqa: E402
from tachyonpulse.sampler.cli import app as sampler_app  # noqa: E402
from tachyonpulse.watcher.cli import app as watcher_app  # noqa: E402

app.add_typer(sampler_app, name="attach", help="Attach to PID and sample stacks")
app.add_typer(detector_app, name="detect", help="Detect event-loop blockers")
app.add_typer(compiler_app, name="compile", help="Parse, fold, and diff profiles")
app.add_typer(dashboard_app, name="serve", help="Start live dashboard server")
app.add_typer(watcher_app, name="watch", help="Watch process health and auto-dump")
app.add_typer(analyzer_app, name="analyze", help="Analyze hung-process dumps")


def cli_main() -> None:
    """Entry point for console script."""
    try:
        app()
    except KeyboardInterrupt:
        console.print("\n[yellow]Interrupted[/yellow]")
        sys.exit(130)
    except Exception as e:
        console.print(f"[red]Error:[/red] {e}")
        sys.exit(1)


if __name__ == "__main__":
    cli_main()
