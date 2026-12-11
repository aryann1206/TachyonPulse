"""
Dashboard server — FastAPI + WebSocket for live flamegraph streaming.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console

console = Console(stderr=True)

app = typer.Typer(
    name="serve",
    help="Start live dashboard server",
    no_args_is_help=True,
    rich_markup_mode="rich",
)


@app.command()
def serve(
    profile: Annotated[
        Path | None, typer.Option("--profile", "-p", help="Folded profile file to load")
    ] = None,
    host: Annotated[
        str, typer.Option("--host", help="Host to bind to")
    ] = "0.0.0.0",
    port: Annotated[
        int, typer.Option("--port", help="Port to bind to")
    ] = 8080,
    interval: Annotated[
        float, typer.Option("--interval", help="Update interval in seconds")
    ] = 2.0,
) -> None:
    """
    Start the live dashboard server with WebSocket streaming.
    """
    console.print(f"[bold]Starting dashboard on {host}:{port}[/bold]")
    if profile:
        console.print(f"Loading profile: {profile}")

    console.print("[red]Not yet implemented: FastAPI + WebSocket server[/red]")
    raise typer.Exit(1)


# Also export as 'app' for direct uvicorn usage
# from fastapi import FastAPI
# app = FastAPI(title="TachyonPulse Dashboard")
