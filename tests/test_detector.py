"""
Tests for the detector module (event-loop blocker detection).
"""


from tachyonpulse.detector.core import BlockerDetector, BlockerEvent


class TestBlockerEvent:
    """Tests for BlockerEvent dataclass."""

    def test_basic_event(self) -> None:
        event = BlockerEvent(
            timestamp_ns=1_000_000_000,
            task_id=42,
            coroutine="my_handler",
            filename="app.py",
            lineno=10,
            duration_ms=52.3,
            async_stack=("event_loop", "run_forever", "handle_request", "my_handler"),
        )
        assert event.task_id == 42
        assert event.coroutine == "my_handler"
        assert event.duration_ms == 52.3
        assert len(event.async_stack) == 4

    def test_to_json(self) -> None:
        event = BlockerEvent(
            timestamp_ns=1_000_000_000,
            task_id=42,
            coroutine="my_handler",
            filename="app.py",
            lineno=10,
            duration_ms=52.3,
            async_stack=("event_loop", "handle_request", "my_handler"),
        )
        json_data = event.to_json()
        assert json_data["task_id"] == 42
        assert json_data["coroutine"] == "my_handler"
        assert json_data["duration_ms"] == 52.3
        assert json_data["async_stack"] == [
            "event_loop",
            "handle_request",
            "my_handler",
        ]


class TestBlockerDetector:
    """Tests for BlockerDetector class."""

    def test_init(self) -> None:
        detector = BlockerDetector(threshold_ms=20.0)
        assert detector.threshold_ms == 20.0
        assert detector._events == []

    def test_record_entry_exit(self) -> None:
        detector = BlockerDetector(threshold_ms=20.0)
        # Record entry
        detector.record_entry(42, "slow_handler", "app.py", 25, 1_000_000_000)
        # Record exit after 50ms
        event = detector.record_exit(42, 1_050_000_000)
        assert event is not None
        assert event.duration_ms == 50.0
        assert len(detector._events) == 1
        assert detector._events[0] is event

    def test_record_exit_below_threshold(self) -> None:
        detector = BlockerDetector(threshold_ms=20.0)
        detector.record_entry(42, "fast_handler", "app.py", 10, 1_000_000_000)
        # Exit after only 10ms (below threshold)
        event = detector.record_exit(42, 1_010_000_000)
        assert event is None
        assert len(detector._events) == 0

    def test_get_events(self) -> None:
        detector = BlockerDetector(threshold_ms=20.0)
        detector.record_entry(1, "a", "a.py", 1, 1_000_000_000)
        detector.record_exit(1, 1_025_000_000)  # 25ms
        detector.record_entry(2, "b", "b.py", 2, 2_000_000_000)
        detector.record_exit(2, 2_030_000_000)  # 30ms
        events = detector.get_events()
        assert len(events) == 2

    def test_clear(self) -> None:
        detector = BlockerDetector(threshold_ms=20.0)
        detector.record_entry(1, "a", "a.py", 1, 1_000_000_000)
        detector.record_exit(1, 1_025_000_000)
        detector.clear()
        assert detector.get_events() == []
