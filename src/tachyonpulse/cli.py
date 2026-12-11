"""
Main CLI entry point for TachyonPulse.

Provides top-level command grouping and shared configuration.
"""

import sys
from typing import Annotated

import typer
from rich.console import Console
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


@app.callback()
def main(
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
) -> None:
    """
    TachyonPulse — Attach to running Python processes and profile them
    with near-zero overhead using Python 3.15's Tachyon profiler.
    """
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
