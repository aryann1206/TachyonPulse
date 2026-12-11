# TachyonPulse

**Zero-overhead production async & thread profiler for Python 3.15+**

[![CI](https://github.com/tachyonpulse/tachyonpulse/workflows/CI/badge.svg)](https://github.com/tachyonpulse/tachyonpulse/actions)
[![PyPI](https://img.shields.io/pypi/v/tachyonpulse.svg)](https://pypi.org/project/tachyonpulse/)
[![Python](https://img.shields.io/pypi/pyversions/tachyonpulse.svg)](https://pypi.org/project/tachyonpulse/)
[![License](https://img.shields.io/pypi/l/tachyonpulse.svg)](LICENSE)

---

## Overview

TachyonPulse attaches to **running Python processes** (by PID) and profiles them with **near-zero overhead** using Python 3.15's new **Tachyon statistical profiler** (PEP 799) and **frame pointers** (PEP 831).

No code changes. No restarts. No 50% slowdowns like `cProfile`.

### Key Features

| Feature | Description |
|---------|-------------|
| **PID Attachment** | Attach to any running Python 3.15+ process instantly |
| **Async-Aware Stacks** | Reconstructs `await` chains alongside OS thread stacks |
| **Event-Loop Blocker Detection** | Finds coroutines blocking the event loop >20ms (configurable) |
| **Differential Flamegraphs** | Compare Commit A vs Commit B to spot regressions |
| **Live Dashboard** | Real-time flamegraph streaming over WebSockets |
| **Hung-Process Auto-Dump** | Triggers full stack dumps on health check failures |
| **<2% Overhead** | Production-safe at 1000 Hz sampling |

---

## Installation

```bash
# Requires Python 3.15+
pipx install tachyonpulse
# or
pip install tachyonpulse
```

### System Requirements

- **Python 3.15+** (for Tachyon profiler + frame pointers)
- **Linux** (primary target; `ptrace` permissions required)
- **Optional**: `perf` for native symbol resolution

---

## Quickstart

### 1. Find your target PID

```bash
# Example: FastAPI app running on port 8000
pgrep -f "uvicorn.*main:app"
# → 12345
```

### 2. Attach and sample for 30 seconds

```bash
tachyonpulse attach --pid 12345 --duration 30 --output profile.samples
```

### 3. Convert to folded format

```bash
tachyonpulse compile parse profile.samples --output profile.folded
```

### 4. View flamegraph

```bash
# Option A: Use the live dashboard
tachyonpulse serve --profile profile.folded --port 8080
# Open http://localhost:8080

# Option B: Generate static SVG (requires flamegraph.pl)
flamegraph.pl profile.folded > profile.svg
```

### 5. Detect event-loop blockers

```bash
tachyonpulse detect --pid 12345 --threshold-ms 20 --output blockers.jsonl
```

---

## Commands Reference

| Command | Purpose |
|---------|---------|
| `tachyonpulse attach` | Sample a running process |
| `tachyonpulse detect` | Detect event-loop blockers |
| `tachyonpulse compile parse` | Convert raw samples → folded format |
| `tachyonpulse compile diff` | Compare two profiles (regression detection) |
| `tachyonpulse serve` | Start live dashboard |
| `tachyonpulse watch` | Monitor health + auto-dump on failure |
| `tachyonpulse analyze` | Post-mortem dump analysis |

Run `tachyonpulse --help` or `tachyonpulse <command> --help` for details.

---

## Differential Profiling (CI/CD Integration)

Compare performance between commits:

```bash
# Profile current commit
tachyonpulse attach --pid 12345 --duration 60 --output current.samples
tachyonpulse compile parse current.samples --output current.folded

# Profile baseline (e.g., main branch)
git stash
# ... restart app, get new PID ...
tachyonpulse attach --pid 67890 --duration 60 --output baseline.samples
tachyonpulse compile parse baseline.samples --output baseline.folded
git stash pop

# Diff them
tachyonpulse compile diff baseline.folded current.folded --output diff.json
```

GitHub Action available: `tachyonpulse/diff-action`

---

## Architecture

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│   Target App    │────▶│  TachyonPulse    │────▶│  Dashboard /    │
│   (PID 12345)   │     │  Sampler         │     │  CLI Tools      │
│   Python 3.15+  │     │  (PEP 799/831)   │     │                 │
└─────────────────┘     └──────────────────┘     └─────────────────┘
                              │
                    ┌─────────┴─────────┐
                    ▼                   ▼
            ┌───────────────┐   ┌───────────────┐
            │  Blockers     │   │  Compiler     │
            │  (sys.monitor)│   │  (Diff/Fold)  │
            └───────────────┘   └───────────────┘
```

---

## Development

```bash
# Clone
git clone https://github.com/tachyonpulse/tachyonpulse.git
cd tachyonpulse

# Install dev dependencies
pip install -e .[dev]
pre-commit install

# Run tests
pytest -v

# Lint & type-check
ruff check src tests
pyright src

# Build
python -m build
```

---

## How It Works

### Tachyon Profiler (PEP 799)

Python 3.15 introduces a new statistical profiling interface that:
- Samples at configurable frequency (default 1000 Hz)
- Uses hardware performance counters where available
- Adds **<1% overhead** typical
- No GIL contention during sampling

### Frame Pointers (PEP 831)

Python 3.15 compiles with frame pointers enabled by default on x86-64, enabling:
- Fast stack walking without pausing the target
- Async/await chain reconstruction via `cr_await`/`cr_frame`
- Native + Python frame unification

### sys.monitoring (PEP 669)

Used for event-loop blocker detection:
- `PY_AWAIT` / `PY_RESUME` / `PY_YIELD` callbacks
- Microsecond-resolution timing per coroutine
- Zero overhead when not monitoring

---

## Configuration

Create `~/.config/tachyonpulse/config.toml`:

```toml
[sampler]
default_frequency_hz = 1000
default_duration_sec = 30
async_aware = true

[detector]
blocker_threshold_ms = 20
output_format = "jsonl"

[dashboard]
host = "0.0.0.0"
port = 8080
update_interval_sec = 2
```

---

## License

MIT License — see [LICENSE](LICENSE) for details.

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development guidelines.

---

## Roadmap

- [ ] eBPF-based sampling (Linux 5.10+)
- [ ] Windows support (ETW)
- [ ] Python 3.14 compatibility layer
- [ ] Memory profiling integration (`tracemalloc`)
- [ ] Distributed tracing correlation
- [ ] Plugin system for custom analyzers

---

**Made with ❤️ for Python production debugging**