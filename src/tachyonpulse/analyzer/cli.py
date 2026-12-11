"""
CLI for the analyzer — post-mortem dump analysis.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

from tachyonpulse.analyzer.core import DumpAnalyzer

console = Console(stderr=True)

app = typer.Typer(
    name="analyze",
    help="Analyze hung-process dumps",
    no_args_is_help=True,
    rich_markup_mode="rich",
)


@app.command()
def analyze(
    dump: Annotated[Path, typer.Argument(help="Dump file to analyze")],
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Output HTML report file")
    ] = None,
    format: Annotated[
        str, typer.Option("--format", help="Output format: html, json, text")
    ] = "text",
) -> None:
    """
    Analyze a hung-process dump file and generate a report.
    """
    console.print(f"[bold]Analyzing dump:[/bold] {dump}")

    analyzer = DumpAnalyzer()

    try:
        report = analyzer.analyze(dump)

        if format == "html":
            html = report.to_html()
            if output:
                output.write_text(html)
                console.print(f"[green]HTML report written to {output}[/green]")
            else:
                console.print(html)
        elif format == "json":
            import json

            data = {
                "dump_path": str(report.dump_path),
                "timestamp": report.timestamp,
                "blocked_coroutine": report.blocked_coroutine,
                "blocking_thread": report.blocking_thread,
                "lock_contention": report.lock_contention,
                "memory_growth_mb": report.memory_growth_mb,
                "recommendations": report.recommendations,
            }
            if output:
                output.write_text(json.dumps(data, indent=2))
                console.print(f"[green]JSON report written to {output}[/green]")
            else:
                console.print_json(json.dumps(data))
        else:
            # Text format
            console.print(f"Timestamp: {report.timestamp}")
            console.print(f"Blocked Coroutine: {report.blocked_coroutine or 'None'}")
            console.print(f"Blocking Thread: {report.blocking_thread or 'N/A'}")
            console.print("Lock Contention:")
            for item in report.lock_contention:
                console.print(f"  - {item}")
            console.print("Recommendations:")
            for rec in report.recommendations:
                console.print(f"  - {rec}")

    except NotImplementedError as e:
        console.print(f"[red]Not implemented:[/red] {e}")
        raise typer.Exit(1)


@app.command()
def diff(
    baseline: Annotated[Path, typer.Argument(help="Baseline dump file")],
    incident: Annotated[Path, typer.Argument(help="Incident dump file")],
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Output report file")
    ] = None,
) -> None:
    """
    Compare two dump files to identify differences.
    """
    console.print("[bold]Diffing dumps:[/bold]")
    console.print(f"  Baseline: {baseline}")
    console.print(f"  Incident: {incident}")

    analyzer = DumpAnalyzer()

    try:
        report = analyzer.diff_dumps(baseline, incident)
        console.print("[green]Diff analysis complete[/green]")
        if output:
            output.write_text(report.to_html())
            console.print(f"[green]HTML report written to {output}[/green]")
    except NotImplementedError as e:
        console.print(f"[red]Not implemented:[/red] {e}")
        raise typer.Exit(1)
