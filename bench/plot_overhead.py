#!/usr/bin/env python3
"""Generate matplotlib charts from benchmark results."""

import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')  # Non-interactive backend
import matplotlib.pyplot as plt
import numpy as np


def load_results(path: Path) -> dict:
    with path.open() as f:
        return json.load(f)


def plot_throughput(results: dict, output_dir: Path):
    """Plot throughput vs frequency."""
    fig, ax = plt.subplots(figsize=(10, 6))

    # Baseline
    baseline_ops = results["baseline"]["ops_per_sec"]

    # Frequency sweep
    freq_data = results["frequency_sweep"]
    frequencies = [int(k.replace("hz", "")) for k in freq_data.keys()]
    ops = [v["ops_per_sec"] for v in freq_data.values()]

    # Sort by frequency
    sorted_data = sorted(zip(frequencies, ops))
    frequencies, ops = zip(*sorted_data)

    ax.plot(frequencies, ops, 'bo-', label='With Profiler', linewidth=2, markersize=8)
    ax.axhline(y=baseline_ops, color='r', linestyle='--', label=f'Baseline ({baseline_ops:.1f} ops/sec)', linewidth=2)

    ax.set_xlabel('Sampling Frequency (Hz)', fontsize=12)
    ax.set_ylabel('Throughput (ops/sec)', fontsize=12)
    ax.set_title('TachyonPulse Throughput vs Sampling Frequency\n(sys.monitoring fallback)', fontsize=14)
    ax.set_xscale('log')
    ax.set_xticks(frequencies)
    ax.set_xticklabels([str(f) for f in frequencies])
    ax.legend(fontsize=11)
    ax.grid(True, alpha=0.3)

    # Add value labels
    for f, o in zip(frequencies, ops):
        ax.annotate(f'{o:.1f}', (f, o), textcoords="offset points", xytext=(0, 10), ha='center')

    plt.tight_layout()
    plt.savefig(output_dir / 'throughput_vs_frequency.png', dpi=150)
    plt.close()


def plot_overhead(results: dict, output_dir: Path):
    """Plot overhead percentage vs frequency."""
    fig, ax = plt.subplots(figsize=(10, 6))

    baseline_ops = results["baseline"]["ops_per_sec"]

    # 15s runs
    keys = ["with_profiler_500hz", "with_profiler_1000hz", "with_profiler_2000hz"]
    labels = ["500 Hz", "1000 Hz", "2000 Hz"]
    overheads = []

    for k in keys:
        overhead_key = f"{k}_overhead_percent"
        if overhead_key in results:
            overheads.append(results[overhead_key])
        else:
            profiler_ops = results[k]["ops_per_sec"]
            overhead = ((baseline_ops - profiler_ops) / baseline_ops) * 100
            overheads.append(overhead)

    colors = ['green' if o < 2 else 'orange' if o < 10 else 'red' for o in overheads]
    bars = ax.bar(labels, overheads, color=colors, alpha=0.7, edgecolor='black', width=0.6)

    ax.axhline(y=2, color='red', linestyle='--', linewidth=2, label='Target (2%)')
    ax.set_ylabel('Throughput Overhead (%)', fontsize=12)
    ax.set_title('TachyonPulse Overhead vs Sampling Frequency\n(15-second runs, sys.monitoring fallback)', fontsize=14)
    ax.legend(fontsize=11)
    ax.grid(True, alpha=0.3, axis='y')

    # Add value labels on bars
    for bar, o in zip(bars, overheads):
        ax.annotate(f'{o:.1f}%', (bar.get_x() + bar.get_width()/2, bar.get_height()),
                   textcoords="offset points", xytext=(0, 5), ha='center', fontweight='bold')

    plt.tight_layout()
    plt.savefig(output_dir / 'overhead_vs_frequency.png', dpi=150)
    plt.close()


def plot_latency(results: dict, output_dir: Path):
    """Plot latency percentiles vs frequency."""
    fig, ax = plt.subplots(figsize=(10, 6))

    # Baseline
    baseline_p99 = results["baseline"]["latency_p99_ms"]
    baseline_p95 = results["baseline"]["latency_p95_ms"]
    baseline_p50 = results["baseline"]["latency_p50_ms"]

    # Frequency sweep
    freq_data = results["frequency_sweep"]
    frequencies = [int(k.replace("hz", "")) for k in freq_data.keys()]
    p50 = [v["latency_p50_ms"] for v in freq_data.values()]
    p95 = [v["latency_p95_ms"] for v in freq_data.values()]
    p99 = [v["latency_p99_ms"] for v in freq_data.values()]

    sorted_data = sorted(zip(frequencies, p50, p95, p99))
    frequencies, p50, p95, p99 = zip(*sorted_data)

    ax.plot(frequencies, p50, 'g^-', label='P50', linewidth=2, markersize=8)
    ax.plot(frequencies, p95, 'bs-', label='P95', linewidth=2, markersize=8)
    ax.plot(frequencies, p99, 'ro-', label='P99', linewidth=2, markersize=8)

    # Baseline lines
    ax.axhline(y=baseline_p50, color='g', linestyle=':', alpha=0.5, label=f'Baseline P50 ({baseline_p50:.1f}ms)')
    ax.axhline(y=baseline_p95, color='b', linestyle=':', alpha=0.5, label=f'Baseline P95 ({baseline_p95:.1f}ms)')
    ax.axhline(y=baseline_p99, color='r', linestyle=':', alpha=0.5, label=f'Baseline P99 ({baseline_p99:.1f}ms)')

    ax.set_xlabel('Sampling Frequency (Hz)', fontsize=12)
    ax.set_ylabel('Latency (ms)', fontsize=12)
    ax.set_title('TachyonPulse Latency Percentiles vs Sampling Frequency', fontsize=14)
    ax.set_xscale('log')
    ax.set_xticks(frequencies)
    ax.set_xticklabels([str(f) for f in frequencies])
    ax.legend(fontsize=10, loc='upper left')
    ax.grid(True, alpha=0.3)

    plt.tight_layout()
    plt.savefig(output_dir / 'latency_vs_frequency.png', dpi=150)
    plt.close()


def main():
    results_path = Path("bench/overhead_results.json")
    output_dir = Path("bench/charts")
    output_dir.mkdir(exist_ok=True)

    results = load_results(results_path)

    print("Generating charts...")
    plot_throughput(results, output_dir)
    print("  - throughput_vs_frequency.png")
    plot_overhead(results, output_dir)
    print("  - overhead_vs_frequency.png")
    plot_latency(results, output_dir)
    print("  - latency_vs_frequency.png")

    print(f"\nCharts saved to {output_dir}")


if __name__ == "__main__":
    main()