#!/usr/bin/env python3
"""
Overhead Benchmark Script

Runs a CPU-intensive workload with and without profiler attached,
measures RPS/latency with and without profiler.

Target: < 2% throughput degradation at 1000 Hz sampling.
"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any


@dataclass
class BenchmarkResult:
    """Results from a single benchmark run."""
    name: str
    duration_sec: float
    total_operations: int
    successful_operations: int
    failed_operations: int
    ops_per_sec: float
    latency_avg_ms: float
    latency_p50_ms: float
    latency_p95_ms: float
    latency_p99_ms: float
    latency_max_ms: float
    errors: list[str]


class CPULoadGenerator:
    """CPU-intensive workload generator."""

    def __init__(
        self,
        concurrency: int = 4,
        duration_sec: float = 10.0,
    ):
        self.concurrency = concurrency
        self.duration_sec = duration_sec
        self.latencies: list[float] = []
        self.errors: list[str] = []
        self.success_count = 0
        self.fail_count = 0
        self._stop_event = asyncio.Event()

    def _cpu_work(self) -> int:
        """CPU-intensive work: compute fibonacci or similar."""
        # Simulate CPU work
        x = 0
        for i in range(50000):
            x += i * i
        return x

    async def _worker(self) -> None:
        """Worker that continuously does CPU work until stopped."""
        while not self._stop_event.is_set():
            start = time.perf_counter()
            try:
                self._cpu_work()
                latency = (time.perf_counter() - start) * 1000
                self.latencies.append(latency)
                self.success_count += 1
            except Exception as e:
                self.fail_count += 1
                self.errors.append(str(e))
            # Small yield to allow other tasks
            await asyncio.sleep(0)

    async def run(self) -> BenchmarkResult:
        """Run the benchmark."""
        self.latencies = []
        self.errors = []
        self.success_count = 0
        self.fail_count = 0
        self._stop_event.clear()

        # Run workers
        workers = [
            asyncio.create_task(self._worker())
            for _ in range(self.concurrency)
        ]

        start_time = time.perf_counter()
        await asyncio.sleep(self.duration_sec)
        self._stop_event.set()
        actual_duration = time.perf_counter() - start_time

        # Wait for workers to finish
        await asyncio.gather(*workers, return_exceptions=True)

        # Calculate statistics
        total = self.success_count + self.fail_count
        ops_per_sec = self.success_count / actual_duration if actual_duration > 0 else 0

        latencies = sorted(self.latencies)
        if latencies:
            latency_avg = sum(latencies) / len(latencies)
            latency_p50 = latencies[len(latencies) // 2]
            latency_p95 = latencies[int(len(latencies) * 0.95)]
            latency_p99 = latencies[int(len(latencies) * 0.99)]
            latency_max = latencies[-1]
        else:
            latency_avg = latency_p50 = latency_p95 = latency_p99 = latency_max = 0.0

        return BenchmarkResult(
            name="cpu_load",
            duration_sec=actual_duration,
            total_operations=total,
            successful_operations=self.success_count,
            failed_operations=self.fail_count,
            ops_per_sec=ops_per_sec,
            latency_avg_ms=latency_avg,
            latency_p50_ms=latency_p50,
            latency_p95_ms=latency_p95,
            latency_p99_ms=latency_p99,
            latency_max_ms=latency_max,
            errors=self.errors[:10],
        )


async def run_with_profiler(duration: float, frequency: int = 1000) -> BenchmarkResult:
    """Run CPU load with profiler attached (self-profiling mode)."""
    # Create a script that does CPU work with profiler
    script = f"""
import sys
import os
import asyncio
import time
sys.path.insert(0, r"{Path.cwd() / 'src'}")

from tachyonpulse.sampler.core import create_sampler

async def cpu_work():
    x = 0
    for i in range(50000):
        x += i * i
    return x

async def worker():
    while True:
        start = time.perf_counter()
        await cpu_work()
        latency = (time.perf_counter() - start) * 1000
        print(f"LATENCY:{{latency}}")
        await asyncio.sleep(0)

async def main():
    # Start sampler in background
    sampler = create_sampler(
        pid=os.getpid(),
        frequency_hz={frequency},
        duration_sec={duration},
        output_path=r"{Path.cwd() / 'bench' / f'profile_{frequency}hz.speedscope.json'}",
        force_monitoring=True,
    )

    workers = [asyncio.create_task(worker()) for _ in range(4)]

    with sampler:
        await asyncio.sleep({duration})
    
    for w in workers:
        w.cancel()
    await asyncio.gather(*workers, return_exceptions=True)

if __name__ == "__main__":
    asyncio.run(main())
"""

    # Write script to temp file
    import tempfile
    with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
        script_path = Path(f.name)
        f.write(script)

    try:
        env = {**os.environ, "PYTHONPATH": str(Path.cwd() / "src")}
        cmd = [sys.executable, str(script_path)]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            env=env,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )

        stdout, stderr = await proc.communicate()

        # Parse latencies from output
        latencies = []
        for line in stdout.decode().split("\n"):
            if line.startswith("LATENCY:"):
                try:
                    latencies.append(float(line.split(":")[1]))
                except (ValueError, IndexError):
                    pass

        # Calculate stats
        total_ops = len(latencies)
        if latencies:
            latencies_sorted = sorted(latencies)
            latency_avg = sum(latencies) / len(latencies)
            latency_p50 = latencies_sorted[len(latencies_sorted) // 2]
            latency_p95 = latencies_sorted[int(len(latencies_sorted) * 0.95)]
            latency_p99 = latencies_sorted[int(len(latencies_sorted) * 0.99)]
            latency_max = latencies_sorted[-1]
        else:
            latency_avg = latency_p50 = latency_p95 = latency_p99 = latency_max = 0.0

        ops_per_sec = total_ops / duration if duration > 0 else 0

        return BenchmarkResult(
            name=f"with_profiler_{frequency}hz",
            duration_sec=duration,
            total_operations=total_ops,
            successful_operations=total_ops,
            failed_operations=0,
            ops_per_sec=ops_per_sec,
            latency_avg_ms=latency_avg,
            latency_p50_ms=latency_p50,
            latency_p95_ms=latency_p95,
            latency_p99_ms=latency_p99,
            latency_max_ms=latency_max,
            errors=[stderr.decode()[:500]] if stderr else [],
        )

    finally:
        if script_path.exists():
            script_path.unlink()


async def run_baseline(duration: float) -> BenchmarkResult:
    """Run CPU load without profiler (baseline)."""
    gen = CPULoadGenerator(concurrency=4, duration_sec=duration)
    result = await gen.run()
    result.name = "baseline"
    return result


async def run_benchmarks() -> dict[str, Any]:
    """Run all benchmarks and return results."""
    results = {}

    # Ensure bench output directory
    Path("bench").mkdir(exist_ok=True)

    print("=" * 60)
    print("TachyonPulse Overhead Benchmark (Self-Profiling Mode)")
    print("=" * 60)

    # 1. Baseline benchmark (no profiler)
    print("\n[1/4] Running baseline benchmark (no profiler)...")
    baseline = await run_baseline(15.0)
    results["baseline"] = asdict(baseline)
    print(f"      Ops/sec: {baseline.ops_per_sec:.1f}, Avg Latency: {baseline.latency_avg_ms:.2f}ms")

    # 2. With profiler at 1000 Hz
    print("\n[2/4] Running benchmark WITH profiler (1000 Hz)...")
    with_profiler = await run_with_profiler(15.0, frequency=1000)
    results["with_profiler_1000hz"] = asdict(with_profiler)
    print(f"      Ops/sec: {with_profiler.ops_per_sec:.1f}, Avg Latency: {with_profiler.latency_avg_ms:.2f}ms")

    # 3. With profiler at 500 Hz
    print("\n[3/4] Running benchmark WITH profiler (500 Hz)...")
    with_profiler_500 = await run_with_profiler(10.0, frequency=500)
    results["with_profiler_500hz"] = asdict(with_profiler_500)
    print(f"      Ops/sec: {with_profiler_500.ops_per_sec:.1f}, Avg Latency: {with_profiler_500.latency_avg_ms:.2f}ms")

    # 4. With profiler at 2000 Hz
    print("\n[4/4] Running benchmark WITH profiler (2000 Hz)...")
    with_profiler_2000 = await run_with_profiler(10.0, frequency=2000)
    results["with_profiler_2000hz"] = asdict(with_profiler_2000)
    print(f"      Ops/sec: {with_profiler_2000.ops_per_sec:.1f}, Avg Latency: {with_profiler_2000.latency_avg_ms:.2f}ms")

    # Calculate overhead
    print("\n[Analysis] Calculating overhead...")
    baseline_ops = results["baseline"]["ops_per_sec"]
    
    for key in ["with_profiler_500hz", "with_profiler_1000hz", "with_profiler_2000hz"]:
        profiler_ops = results[key]["ops_per_sec"]
        if baseline_ops > 0:
            overhead_pct = ((baseline_ops - profiler_ops) / baseline_ops) * 100
            results[f"{key}_overhead_percent"] = overhead_pct
            freq = key.split("_")[-1].replace("hz", "")
            print(f"      {freq} Hz: Baseline={baseline_ops:.1f}, Profiler={profiler_ops:.1f}, Overhead={overhead_pct:.2f}%")
            if overhead_pct < 2.0:
                print(f"        PASS: Overhead < 2%")
            else:
                print(f"        FAIL: Overhead >= 2%")

    # Frequency sweep
    print("\n[Frequency Sweep] Testing at different sampling frequencies...")
    freq_results = {}
    for freq in [100, 250, 500, 1000, 2000]:
        print(f"      Testing {freq} Hz...")
        freq_result = await run_with_profiler(5.0, frequency=freq)
        freq_results[f"{freq}hz"] = asdict(freq_result)
        print(f"         Ops/sec: {freq_result.ops_per_sec:.1f}")

    results["frequency_sweep"] = freq_results

    return results


def generate_ascii_chart(results: dict[str, Any]) -> str:
    """Generate ASCII charts from results."""
    lines = []
    lines.append("\n" + "=" * 60)
    lines.append("ASCII CHARTS")
    lines.append("=" * 60)

    # Ops/sec comparison
    baseline_ops = results["baseline"]["ops_per_sec"]
    
    lines.append("\nOps/sec Comparison:")
    lines.append(f"  Baseline:      {'#' * int(baseline_ops / 10)} {baseline_ops:.1f}")
    
    for key in ["with_profiler_500hz", "with_profiler_1000hz", "with_profiler_2000hz"]:
        if key in results:
            ops = results[key]["ops_per_sec"]
            freq = key.split("_")[-1]
            lines.append(f"  {freq:>12}: {'#' * int(ops / 10)} {ops:.1f}")

    # Frequency sweep
    if "frequency_sweep" in results:
        lines.append("\nFrequency Sweep (Ops/sec):")
        for name, data in results["frequency_sweep"].items():
            ops = data["ops_per_sec"]
            lines.append(f"  {name:>8}: {'#' * int(ops / 10)} {ops:.1f}")

    # Latency comparison
    base_lat = results["baseline"]["latency_p99_ms"]
    lines.append("\nP99 Latency (ms):")
    lines.append(f"  Baseline:      {'#' * int(base_lat / 5)} {base_lat:.1f}")
    
    for key in ["with_profiler_500hz", "with_profiler_1000hz", "with_profiler_2000hz"]:
        if key in results:
            lat = results[key]["latency_p99_ms"]
            freq = key.split("_")[-1]
            lines.append(f"  {freq:>12}: {'#' * int(lat / 5)} {lat:.1f}")

    return "\n".join(lines)


def save_results(results: dict[str, Any], output_path: Path) -> None:
    """Save results to JSON file."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w") as f:
        json.dump(results, f, indent=2)
    print(f"\nResults saved to {output_path}")


async def main():
    """Main entry point."""
    results = await run_benchmarks()

    # Print summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)

    # Check 1000 Hz overhead
    overhead_1000 = results.get("with_profiler_1000hz_overhead_percent", 0)
    print(f"Throughput Overhead at 1000 Hz: {overhead_1000:.2f}%")
    print(f"Target: < 2%")
    print(f"Status: {'PASS' if overhead_1000 < 2.0 else 'FAIL'}")

    # Generate and print ASCII charts
    ascii_chart = generate_ascii_chart(results).replace('#', '#')
    print(ascii_chart)

    # Save results
    save_results(results, Path("bench/overhead_results.json"))

    # Exit with appropriate code
    sys.exit(0 if overhead_1000 < 2.0 else 1)


if __name__ == "__main__":
    asyncio.run(main())