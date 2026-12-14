"""
Integration test for TachyonPulse parse command.
Verifies parsing of speedscope JSON to folded format works correctly.
"""

import os
import sys
import json
import tempfile
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent / "src"))

from tachyonpulse.compiler.core import FoldedProfile


def create_test_speedscope_profile():
    """Create a test speedscope JSON profile with known function names."""
    # This simulates a profile with various hot functions
    return {
        "$schema": "https://www.speedscope.app/file-format-schema.json",
        "type": "evented",
        "name": "Test Integration Profile",
        "unit": "nanoseconds",
        "startTime": 1000000000,
        "endTime": 2000000000,
        "events": [
            # 100 samples of main -> process_request -> handle_json -> parse_json
            *[{"type": "sample", "at": 1000000000 + i * 1000000, "thread": "1", "stack": [0, 1, 2, 3]} for i in range(100)],
            # 50 samples of main -> process_request -> handle_json -> validate_json
            *[{"type": "sample", "at": 1000000000 + i * 2000000, "thread": "1", "stack": [0, 1, 2, 4]} for i in range(50)],
            # 30 samples of main -> background_worker -> cpu_intensive_task
            *[{"type": "sample", "at": 1000000000 + i * 3000000, "thread": "2", "stack": [0, 5, 6]} for i in range(30)],
            # 20 samples of main -> background_worker -> io_task
            *[{"type": "sample", "at": 1000000000 + i * 5000000, "thread": "2", "stack": [0, 5, 7]} for i in range(20)],
            # 10 samples of sync_block (event loop blocker)
            *[{"type": "sample", "at": 1000000000 + i * 10000000, "thread": "1", "stack": [0, 1, 8]} for i in range(10)],
        ],
        "profiles": [
            {"type": "evented", "name": "Thread 1", "unit": "nanoseconds", "startTime": 1000000000, "endTime": 2000000000, "events": list(range(190))},
            {"type": "evented", "name": "Thread 2", "unit": "nanoseconds", "startTime": 1000000000, "endTime": 2000000000, "events": list(range(190, 240))},
        ],
        "shared": {
            "frames": [
                {"function": 0, "line": 1, "column": 0},   # main
                {"function": 1, "line": 10, "column": 0},  # process_request
                {"function": 2, "line": 20, "column": 0},  # handle_json
                {"function": 3, "line": 30, "column": 0},  # parse_json
                {"function": 4, "line": 40, "column": 0},  # validate_json
                {"function": 5, "line": 50, "column": 0},  # background_worker
                {"function": 6, "line": 60, "column": 0},  # cpu_intensive_task
                {"function": 7, "line": 70, "column": 0},  # io_task
                {"function": 8, "line": 80, "column": 0},  # sync_block
            ],
            "functions": [
                {"name": "main", "file": 0},
                {"name": "process_request", "file": 0},
                {"name": "handle_json", "file": 0},
                {"name": "parse_json", "file": 0},
                {"name": "validate_json", "file": 0},
                {"name": "background_worker", "file": 0},
                {"name": "cpu_intensive_task", "file": 0},
                {"name": "io_task", "file": 0},
                {"name": "sync_block", "file": 0},
            ],
            "files": [{"name": "app.py"}]
        }
    }


def test_parse_command():
    """Test the parse command by creating a test profile and parsing it."""
    print("Creating test speedscope profile...")
    speedscope_data = create_test_speedscope_profile()
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.speedscope.json', delete=False) as f:
        json.dump(speedscope_data, f)
        input_path = Path(f.name)
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.folded', delete=False) as f:
        output_path = Path(f.name)
    
    try:
        print(f"Parsing {input_path} -> {output_path}")
        
        # Parse the speedscope JSON
        profile = FoldedProfile.from_speedscope_file(input_path)
        
        print(f"Total samples: {profile.total_samples}")
        print(f"Unique stacks: {len(profile.stacks)}")
        
        # Write folded output
        folded = profile.to_folded()
        output_path.write_text(folded)
        
        # Show top functions
        top = profile.top_functions(20)
        print("\nTop 20 functions by sample count:")
        for i, (func, count) in enumerate(top, 1):
            pct = (count / profile.total_samples) * 100
            print(f"  {i:2d}. {func}: {count} ({pct:.1f}%)")
        
        # Verify folded format is correct
        print("\nFolded output:")
        for line in folded.strip().split('\n')[:10]:
            print(f"  {line}")
        
        # Verify expected functions are present
        function_totals = profile.function_totals()
        expected_functions = [
            "main",
            "process_request", 
            "handle_json",
            "parse_json",
            "validate_json",
            "background_worker",
            "cpu_intensive_task",
            "io_task",
            "sync_block",
        ]
        
        print("\nVerifying expected functions:")
        all_found = True
        for func in expected_functions:
            if func in function_totals:
                count = function_totals[func]
                pct = (count / profile.total_samples) * 100
                print(f"  [OK] {func}: {count} samples ({pct:.1f}%)")
            else:
                print(f"  [MISSING] {func}: NOT FOUND")
                all_found = False
        
        # Verify folded format compatibility with flamegraph.pl
        # Each line should be: "frame1;frame2;frame3 count"
        for line in folded.strip().split('\n'):
            if line.strip():
                parts = line.rsplit(' ', 1)
                if len(parts) != 2:
                    print(f"[FAIL] Invalid folded format: {line}")
                    all_found = False
                try:
                    count = int(parts[1])
                    frames = parts[0].split(';')
                    if not frames or frames == ['']:
                        print(f"[FAIL] No frames in: {line}")
                        all_found = False
                except ValueError:
                    print(f"[FAIL] Invalid count in: {line}")
                    all_found = False
        
        # Verify CLI parse command works
        print("\nTesting CLI parse command...")
        import subprocess
        result = subprocess.run([
            sys.executable, "-m", "tachyonpulse.compiler.cli",
            "parse", str(input_path),
            "-o", str(output_path.with_suffix('.cli.folded')),
            "--top-n", "10"
        ], capture_output=True, text=True, cwd=Path(__file__).parent, env={**os.environ, "PYTHONPATH": str(Path(__file__).parent / "src")})
        
        if result.returncode == 0:
            print("  [OK] CLI parse command succeeded")
            cli_output = output_path.with_suffix('.cli.folded')
            if cli_output.exists():
                cli_folded = cli_output.read_text()
                if cli_folded.strip() == folded.strip():
                    print("  [OK] CLI output matches direct parsing")
                else:
                    print("  [WARN] CLI output differs from direct parsing")
        else:
            print(f"  [FAIL] CLI parse command failed: {result.stderr}")
            all_found = False
        
        if all_found:
            print("\n[PASS] Integration test PASSED")
            return True
        else:
            print("\n[FAIL] Integration test FAILED")
            return False
            
    finally:
        for p in [input_path, output_path, output_path.with_suffix('.cli.folded')]:
            if p.exists():
                p.unlink()


if __name__ == "__main__":
    success = test_parse_command()
    sys.exit(0 if success else 1)