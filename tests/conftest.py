"""
Pytest configuration and shared fixtures for TachyonPulse tests.
"""

import sys
from pathlib import Path

import pytest

# Ensure src is on path for imports
SRC_ROOT = Path(__file__).parent.parent / "src"
sys.path.insert(0, str(SRC_ROOT))


@pytest.fixture(scope="session")
def sample_folded_profile() -> str:
    """A simple folded stack profile for testing."""
    return """func_a;func_b;func_c 100
func_a;func_b;func_d 50
func_x;func_y 75
func_x;func_z 25"""


@pytest.fixture(scope="session")
def complex_folded_profile() -> str:
    """A more complex folded profile with multiple threads."""
    return """main;thread_func;worker;process_item 200
main;thread_func;worker;process_item;serialize 150
main;thread_func;worker;process_item;validate 50
main;event_loop;run_forever;handle_request 180
main;event_loop;run_forever;handle_request;async_db_query 120
main;event_loop;run_forever;handle_request;async_cache_get 60
native_thread;native_worker;native_process 90"""


def pytest_configure(config: pytest.Config) -> None:
    """Configure custom markers."""
    config.addinivalue_line("markers", "integration: marks tests as integration tests")
    config.addinivalue_line("markers", "slow: marks tests as slow")
    config.addinivalue_line("markers", "requires_root: marks tests that require root privileges")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Auto-mark tests based on location."""
    for item in items:
        if "integration" in str(item.fspath):
            item.add_marker(pytest.mark.integration)
        if "slow" in item.name:
            item.add_marker(pytest.mark.slow)
