"TachyonPulse": Zero-Overhead Production
Async & Thread Profiler
Domain: Observability, APM & Interpreter Internals
Problem Statement: Debugging performance bottlenecks in live production Python services—especially
mixed asyncio + multi-threaded backends—is notoriously painful. Traditional profilers like cProfile add
massive CPU overhead (often slowing apps by 50%+) and require code modifications or service restarts,
making them unusable during live production outages.
Use Case: A senior SRE is investigating a sudden p99 latency spike in a live FastAPI + background-worker
microservice. Instead of restarting the service, they point TachyonPulse at the running process ID (PID).
Leveraging Python 3.15's new Tachyon high-frequency statistical sampling profiler (PEP 799) and default
frame pointers (PEP 831), TachyonPulse attaches externally with zero code changes and near-zero
overhead. Using --async-aware stack walking, it instantly isolates a rogue synchronous json.loads() call
blocking the asyncio event loop inside a deeply nested coroutine and renders a live interactive differential
flamegraph in the browser.
Key Modules:
• External Sampler Engine (Python 3.15 profiling / Tachyon): Attaches directly to live target PIDs
to sample both OS thread stacks and asyncio task trees without pausing the target interpreter.
• Event-Loop Blocker Detector (sys.monitoring): Identifies exact coroutines that hold the event
loop longer than a configurable threshold (e.g., greater than 20ms).
• Differential Flamegraph Compiler (Python & Rust): Aggregates millions of raw stack samples into
folded stack formats and computes before/after performance regressions.
• Live APM Dashboard (React & D3-Flamegraph): Streams real-time flamegraphs and hung-process
thread dumps over WebSockets.
Week-wise Development Plan:
Week Interpreter Internals (Tachyon,

sys.monitoring)

Visualization & APM UI (WebSockets,
React)
Week 1 PID Attachment Engine: Build a Python 3.15
CLI wrapper around the new profiling /
Tachyon API to attach to arbitrary running
Python PIDs and capture raw stack traces.

Target Workload Simulator: Create a
chaotic FastAPI + asyncio target app with
deliberate memory leaks, CPU spikes, and
event-loop blockers.

Week 2 Async-Aware Walking: Implement --async-
aware stack reconstruction to map coroutine

await chains cleanly alongside standard OS
thread dumps.

Flamegraph UI: Scaffold the React
dashboard and integrate d3-flame-graph
to render static folded stack profiles.

Mid-
Project

Review

Overhead Audit: Benchmark the target
FastAPI service with and without
TachyonPulse attached; prove throughput
degradation stays under 2%.

Detection Check: Prove TachyonPulse
accurately pinpoints a hidden 50ms
blocking time.sleep() inside an async def
route without modifying the target code.

Week 3 Differential Analysis: Build a comparison
engine that diffs two profiling snapshots
(e.g., Commit A vs. Commit B) to highlight
exact functions that regressed in CPU time.

Live Streaming: Stream sampled stack
frames over WebSockets to update the
React flamegraph continuously every 2
seconds.

Week 4 Hung-Process Snapshots: Implement
automated one-shot dump triggers
whenever a target service's health check
times out, saving full thread/coroutine
tracebacks for post-mortem analysis.

Refine & Polish: Polish the APM
dashboard with search filtering, "Event
Loop Blocker" alerts, and exportable
HTML performance reports.

Final
Review

Deep mastery of Python 3.15's new profiling
subsystem, frame pointers, and non-intrusive
production diagnostics.

A lightweight, self-hosted
Datadog/Pyroscope alternative built
natively for modern Python.