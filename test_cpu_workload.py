"""
Simple CPU-intensive workload for testing TachyonPulse sampling.
"""

import json
import time
import random


def cpu_intensive_json_loads(data: bytes) -> dict:
    """CPU-intensive JSON parsing (sync, blocks thread)"""
    # Parse multiple times to simulate heavy load
    for _ in range(10):
        json.loads(data)
    return {"parsed": True, "size": len(data)}


def generate_large_payload(size_mb: int) -> bytes:
    """Generate a large JSON payload (~size_mb MB)."""
    # Each item ~1KB, so we need size_mb * 1024 items
    item_count = size_mb * 1024
    data = {"items": [{"id": i, "value": "x" * 1000} for i in range(item_count)]}
    return json.dumps(data).encode()


def sync_blocking_sleep(duration: float) -> str:
    """Sync blocking sleep - EVENT LOOP BLOCKER if called in async context"""
    time.sleep(duration)
    return f"slept for {duration}s"


def busy_work():
    """Function that does CPU work."""
    x = 0
    for i in range(100000):
        x += i * i
    return x


def hot_function_a():
    """A hot function that should show up in profiles."""
    result = 0
    for _ in range(50000):
        result += sum(range(100))
    return result


def hot_function_b():
    """Another hot function."""
    data = {"key": "value" * 1000}
    for _ in range(100):
        json.dumps(data)
    return json.loads(json.dumps(data))


def hot_function_c():
    """Function that calls other hot functions."""
    a = hot_function_a()
    b = hot_function_b()
    return a, b


def main():
    print("Starting CPU workload...")
    
    # Generate some payloads
    small_payload = json.dumps({"items": [{"id": i, "value": "x" * 100} for i in range(100)]}).encode()
    large_payload = generate_large_payload(1)  # 1MB
    
    for iteration in range(30):
        # CPU-intensive JSON parsing (should show as hot)
        cpu_intensive_json_loads(small_payload)
        
        # Another CPU function
        hot_function_c()
        
        # Some busy work
        busy_work()
        
        # Occasional sync sleep (blocker)
        if iteration % 10 == 0:
            sync_blocking_sleep(0.01)
        
        # Small delay to allow sampling
        time.sleep(0.05)
    
    print("CPU workload complete!")


if __name__ == "__main__":
    main()