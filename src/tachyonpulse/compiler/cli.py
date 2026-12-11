"""
CLI for the compiler — parse, fold, and diff profiles.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from tachyonpulse.compiler.core import FlamegraphCompiler

console = Console(stderr=True)

app = typer.Typer(
    name="compile",
    help="Parse, fold, and diff profiling data",
    no_args_is_help=True,
    rich_markup_mode="rich",
)


@app.command()
def parse(
    input: Annotated[Path, typer.Argument(help="Input raw samples file")],
    output: Annotated[
        Path, typer.Option("--output", "-o", help="Output folded profile file")
    ] = Path("profile.folded"),
    top_n: Annotated[
        int, typer.Option("--top-n", help="Show top N functions by sample count")
    ] = 20,
) -> None:
    """
    Parse raw samples into folded stack format.

    (Not yet implemented — will use Tachyon raw sample format)
    """
    console.print(f"[yellow]Parsing {input} -> {output}[/yellow]")
    console.print("[red]Not yet implemented[/red]")
    raise typer.Exit(1)


@app.command()
def diff(
    baseline: Annotated[Path, typer.Argument(help="Baseline folded profile (.folded)")],
    current: Annotated[Path, typer.Argument(help="Current folded profile (.folded)")],
    output: Annotated[
        Path | None, typer.Option("--output", "-o", help="Output JSON diff file")
    ] = None,
    format: Annotated[
        str, typer.Option("--format", help="Output format: json, table, folded")
    ] = "table",
    min_delta: Annotated[
        int, typer.Option("--min-delta", help="Minimum absolute delta to show")
    ] = 1,
) -> None:
    """
    Compare two folded profiles and show regressions/improvements.
    """
    console.print("[bold]Diffing profiles:[/bold]")
    console.print(f"  Baseline: {baseline}")
    console.print(f"  Current:  {current}")

    baseline_text = baseline.read_text()
    current_text = current.read_text()

    compiler = FlamegraphCompiler()
    result = compiler.diff(baseline_text, current_text)

    if format == "json":
        import json

        output_data = result.to_json()
        if output:
            output.write_text(json.dumps(output_data, indent=2))
            console.print(f"[green]Written to {output}[/green]")
        else:
            console.print_json(json.dumps(output_data))
        return

    if format == "folded":
        # Output differential folded format (negative counts for regressions)
        # This is a simplified version
        console.print("[yellow]Folded diff output not yet implemented[/yellow]")
        raise typer.Exit(1)

    # Default: table format
    _print_diff_table(result, min_delta)

    if output:
        import json

        output.write_text(json.dumps(result.to_json(), indent=2))
        console.print(f"[green]JSON report written to {output}[/green]")


def _print_diff_table(result, min_delta: int) -> None:
    """Print diff results as rich tables."""
    console.print("\n[bold]Summary:[/bold]")
    console.print(f"  Baseline samples: {result.baseline_total:,}")
    console.print(f"  Current samples:  {result.current_total:,}")
    console.print(f"  Total delta:      {result.total_delta:+,}")

    if result.regressions:
        table = Table(title="🔴 Regressions (more CPU time)", show_header=True)
        table.add_column("Function", style="cyan")
        table.add_column("Baseline", justify="right")
        table.add_column("Current", justify="right")
        table.add_column("Delta", justify="right", style="red")
        table.add_column("Δ%", justify="right", style="red")
        for entry in result.regressions:
            if abs(entry.delta) >= min_delta:
                table.add_row(
                    entry.function,
                    f"{entry.baseline_count:,}",
                    f"{entry.current_count:,}",
                    f"{entry.delta:+,}",
                    f"{entry.delta_percent:+.1f}%",
                )
        console.print(table)

    if result.improvements:
        table = Table(title="🟢 Improvements (less CPU time)", show_header=True)
        table.add_column("Function", style="cyan")
        table.add_column("Baseline", justify="right")
        table.add_column("Current", justify="right")
        table.add_column("Delta", justify="right", style="green")
        table.add_column("Δ%", justify="right", style="green")
        for entry in result.improvements:
            if abs(entry.delta) >= min_delta:
                table.add_row(
                    entry.function,
                    f"{entry.baseline_count:,}",
                    f"{entry.current_count:,}",
                    f"{entry.delta:+,}",
                    f"{entry.delta_percent:+.1f}%",
                )
        console.print(table)

    if result.new_functions:
        table = Table(title="🆕 New Functions", show_header=True)
        table.add_column("Function", style="cyan")
        table.add_column("Count", justify="right")
        for entry in result.new_functions:
            if entry.current_count >= min_delta:
                table.add_row(entry.function, f"{entry.current_count:,}")
        console.print(table)

    if result.removed_functions:
        table = Table(title="🗑️ Removed Functions", show_header=True)
        table.add_column("Function", style="cyan")
        table.add_column("Baseline Count", justify="right")
        for entry in result.removed_functions:
            if entry.baseline_count >= min_delta:
                table.add_row(entry.function, f"{entry.baseline_count:,}")
        console.print(table)

    if not any(
        [
            result.regressions,
            result.improvements,
            result.new_functions,
            result.removed_functions,
        ]
    ):
        console.print("[green]No significant differences found.[/green]")
