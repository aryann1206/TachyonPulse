"""
Chaos Target — FastAPI app with deliberate performance pathologies.

Run with: uvicorn chaos_target.main:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from pydantic import BaseModel

# Global state for memory leak simulation
_leaky_list: list[bytes] = []

# Background task tracking
_background_tasks: set[asyncio.Task] = set()

# Thread pool for sync operations
_thread_pool = ThreadPoolExecutor(max_workers=4)


class HealthResponse(BaseModel):
    status: str
    timestamp: float
    load_factor: float


class ItemResponse(BaseModel):
    id: int
    data: str
    processed: bool


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: launch background workers
    for i in range(3):
        task = asyncio.create_task(background_worker(f"worker-{i}"))
        _background_tasks.add(task)
        task.add_done_callback(_background_tasks.discard)

    yield

    # Shutdown
    for task in _background_tasks:
        task.cancel()
    await asyncio.gather(*_background_tasks, return_exceptions=True)
    _thread_pool.shutdown(wait=False)


app = FastAPI(
    title="Chaos Target",
    description="FastAPI app with deliberate pathologies for TachyonPulse testing",
    version="0.1.0",
    lifespan=lifespan,
)


# --- Background Workers ---

async def background_worker(name: str):
    """Background worker that does mixed async/sync work."""
    while True:
        try:
            # Async work
            await asyncio.sleep(random.uniform(0.1, 0.5))

            # Sync work in thread pool (simulates DB call)
            loop = asyncio.get_event_loop()
            await loop.run_in_executor(_thread_pool, time.sleep, random.uniform(0.01, 0.05))

            # CPU work
            data = {"worker": name, "items": list(range(1000))}
            payload = json.dumps(data).encode()
            await loop.run_in_executor(_thread_pool, cpu_intensive_json_loads, payload)

        except asyncio.CancelledError:
            break
        except Exception:
            pass  # Keep worker alive


# --- Helper functions ---

async def deep_async_chain(n: int) -> str:
    """Deep coroutine chain: a() -> b() -> c() -> d()"""
    async def a():
        await asyncio.sleep(0.001)
        return await b()

    async def b():
        await asyncio.sleep(0.001)
        # Mix in a sync call
        loop = asyncio.get_event_loop()
        await loop.run_in_executor(_thread_pool, time.sleep, 0.001)
        return await c()

    async def c():
        await asyncio.sleep(0.001)
        return await d()

    async def d():
        await asyncio.sleep(0.001)
        return "done"

    return await a()


def cpu_intensive_json_loads(data: bytes) -> dict:
    """CPU-intensive JSON parsing (sync, blocks thread)"""
    # Parse multiple times to simulate heavy load
    for _ in range(10):
        json.loads(data)
    return {"parsed": True, "size": len(data)}


def sync_blocking_sleep(duration: float) -> str:
    """Sync blocking sleep - EVENT LOOP BLOCKER if called in async context"""
    time.sleep(duration)
    return f"slept for {duration}s"


def generate_large_payload(size_mb: int) -> bytes:
    """Generate a large JSON payload (~size_mb MB)."""
    # Each item ~1KB, so we need size_mb * 1024 items
    item_count = size_mb * 1024
    data = {"items": [{"id": i, "value": "x" * 1000} for i in range(item_count)]}
    return json.dumps(data).encode()


# --- Routes ---

@app.get("/health", response_model=HealthResponse)
async def health(request: Request) -> HealthResponse:
    """
    Health check endpoint - times out under load.
    Simulates a health check that degrades under concurrent load.
    """
    # Check concurrent connections (approximate via active background tasks + queue)
    load_factor = len(_background_tasks) / 10.0 + random.uniform(0, 0.3)

    # Under high load, randomly block
    if load_factor > 0.5 and random.random() < 0.3:
        await asyncio.sleep(random.uniform(0.5, 2.0))

    # Also sometimes do sync block (BUG)
    if random.random() < 0.05:
        time.sleep(0.1)  # EVENT LOOP BLOCKER in health check!

    return HealthResponse(status="ok", timestamp=time.time(), load_factor=load_factor)


@app.get("/cpu", response_model=ItemResponse)
async def cpu_route(size_kb: int = 1000) -> ItemResponse:
    """
    CPU-intensive route: parses large JSON payload in thread pool.
    Shows up as hot in thread pool threads.
    """
    # Generate large JSON payload
    data = {"items": [{"id": i, "value": "x" * 100} for i in range(size_kb)]}
    payload = json.dumps(data).encode()

    # Run in thread pool (simulates sync work in async app)
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(_thread_pool, cpu_intensive_json_loads, payload)

    return ItemResponse(id=1, data=str(result), processed=True)


@app.get("/cpu-10mb", response_model=ItemResponse)
async def cpu_10mb_route() -> ItemResponse:
    """
    CPU SPIKE: Parses 10MB JSON payload in hot path.
    This creates massive CPU usage in thread pool.
    """
    # Generate ~10MB payload
    payload = generate_large_payload(10)

    # Run in thread pool - this will spike CPU
    loop = asyncio.get_event_loop()
    result = await loop.run_in_executor(_thread_pool, cpu_intensive_json_loads, payload)

    return ItemResponse(id=1, data=f"parsed 10MB: {result}", processed=True)


@app.get("/async-sleep", response_model=ItemResponse)
async def async_sleep_route(duration: float = 0.1) -> ItemResponse:
    """
    Proper async sleep - yields control to event loop.
    Should NOT show as blocker.
    """
    await asyncio.sleep(duration)
    return ItemResponse(id=2, data=f"async slept {duration}s", processed=True)


@app.get("/sync-block", response_model=ItemResponse)
async def sync_block_route(duration: float = 0.05) -> ItemResponse:
    """
    EVENT LOOP BLOCKER: sync sleep inside async route.
    This is the classic bug - time.sleep() blocks the entire event loop.
    TachyonPulse should detect this as a >20ms blocker.
    """
    # BUG: This blocks the event loop!
    result = sync_blocking_sleep(duration)
    return ItemResponse(id=3, data=result, processed=True)


@app.get("/memory-leak", response_model=ItemResponse)
async def memory_leak_route(size_kb: int = 100) -> ItemResponse:
    """
    Memory leak: accumulates data in global list.
    """
    global _leaky_list
    data = b"x" * (size_kb * 1024)
    _leaky_list.append(data)

    return ItemResponse(
        id=4,
        data=f"leaked {len(_leaky_list)} items ({len(_leaky_list) * size_kb} KB)",
        processed=True,
    )


@app.get("/nested-await", response_model=ItemResponse)
async def nested_await_route(depth: int = 4) -> ItemResponse:
    """
    Deep async call chain for testing async-aware stack walking.
    """
    result = await deep_async_chain(depth)
    return ItemResponse(id=5, data=result, processed=True)


@app.get("/mixed-sync-async", response_model=ItemResponse)
async def mixed_route() -> ItemResponse:
    """
    Mixed sync/async: async -> sync (thread pool) -> async -> sync
    """
    await asyncio.sleep(0.01)

    # Sync in thread pool
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(_thread_pool, time.sleep, 0.01)

    await asyncio.sleep(0.01)

    # Another sync
    await loop.run_in_executor(_thread_pool, time.sleep, 0.01)

    return ItemResponse(id=6, data="mixed sync/async complete", processed=True)


@app.post("/echo")
async def echo_route(payload: dict[str, Any]) -> dict[str, Any]:
    """Echo endpoint for load testing"""
    return {"echo": payload, "timestamp": time.time()}


@app.get("/stats")
async def stats() -> dict[str, Any]:
    """Runtime stats for debugging"""
    return {
        "leaked_items": len(_leaky_list),
        "leaked_kb": len(_leaky_list) * 100,
        "background_tasks": len(_background_tasks),
        "thread_pool_workers": _thread_pool._max_workers,
    }


# --- Main entry ---

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)