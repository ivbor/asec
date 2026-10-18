from __future__ import annotations

from tests.product.test_live_benchmark_task_execution import (
    _live_benchmark_budget_stop_reason,
    _live_benchmark_remaining_seconds,
    _live_benchmark_stall_stop_reason,
    _live_benchmark_stalled_ticks,
    _live_benchmark_terminal_stop_reason,
    _operator_unblock_available,
    _live_progress_tick_tokens,
)


def test_live_benchmark_budget_allows_run_within_limits():
    progress = {"tokens": 150}
    previous = {"tokens": 100}

    assert (
        _live_benchmark_budget_stop_reason(
            progress,
            previous,
            elapsed_seconds=10.0,
            max_seconds=60,
            max_tokens=200,
            max_tick_tokens=75,
        )
        is None
    )


def test_live_benchmark_budget_stops_on_total_tokens():
    progress = {"tokens": 250}
    previous = {"tokens": 100}

    assert (
        _live_benchmark_budget_stop_reason(
            progress,
            previous,
            elapsed_seconds=10.0,
            max_seconds=60,
            max_tokens=200,
            max_tick_tokens=200,
        )
        == "token_budget_exhausted"
    )


def test_live_benchmark_budget_stops_on_tick_tokens():
    progress = {"tokens": 260}
    previous = {"tokens": 100}

    assert (
        _live_benchmark_budget_stop_reason(
            progress,
            previous,
            elapsed_seconds=10.0,
            max_seconds=60,
            max_tokens=500,
            max_tick_tokens=150,
        )
        == "tick_token_budget_exhausted"
    )


def test_live_benchmark_budget_stops_on_elapsed_time():
    progress = {"tokens": 150}
    previous = {"tokens": 100}

    assert (
        _live_benchmark_budget_stop_reason(
            progress,
            previous,
            elapsed_seconds=61.0,
            max_seconds=60,
            max_tokens=500,
            max_tick_tokens=150,
        )
        == "elapsed_budget_exhausted"
    )


def test_live_benchmark_budget_zero_limits_are_unlimited():
    progress = {"tokens": 1_000_000}
    previous = {"tokens": 100}

    assert (
        _live_benchmark_budget_stop_reason(
            progress,
            previous,
            elapsed_seconds=1_000.0,
            max_seconds=0,
            max_tokens=0,
            max_tick_tokens=0,
        )
        is None
    )


def test_live_benchmark_tick_tokens_use_cumulative_delta():
    assert _live_progress_tick_tokens({"tokens": 260}, {"tokens": 100}) == 160
    assert _live_progress_tick_tokens({"tokens": 90}, {"tokens": 100}) == 0
    assert _live_progress_tick_tokens({"tokens": 90}, None) == 90


def test_live_benchmark_remaining_seconds_tracks_wall_clock_budget():
    assert _live_benchmark_remaining_seconds(elapsed_seconds=10.5, max_seconds=60) == 49.5
    assert _live_benchmark_remaining_seconds(elapsed_seconds=60.5, max_seconds=60) == -0.5
    assert _live_benchmark_remaining_seconds(elapsed_seconds=60.5, max_seconds=0) is None


def test_live_benchmark_stall_counter_tracks_identical_progress():
    progress = {
        "task_status": "running",
        "tokens": 100,
        "model_calls": 1,
        "worker_rounds": 1,
        "tools": 1,
        "team_tasks": "blocked:1",
    }

    assert _live_benchmark_stalled_ticks(progress, None, 0) == 0
    assert _live_benchmark_stalled_ticks(progress, dict(progress), 0) == 1
    assert _live_benchmark_stalled_ticks({**progress, "tools": 2}, progress, 3) == 0


def test_live_benchmark_stall_stop_reason_is_optional():
    assert _live_benchmark_stall_stop_reason(stalled_ticks=24, max_stalled_ticks=25) is None
    assert _live_benchmark_stall_stop_reason(stalled_ticks=25, max_stalled_ticks=25) == "no_progress_stall"
    assert _live_benchmark_stall_stop_reason(stalled_ticks=100, max_stalled_ticks=0) is None


def test_live_benchmark_stops_immediately_on_blocked_task():
    assert _live_benchmark_terminal_stop_reason({"task_status": "blocked"}) == "task_blocked"
    assert _live_benchmark_terminal_stop_reason({"task_status": "running"}) is None


def test_live_benchmark_operator_unblock_is_bounded():
    assert _operator_unblock_available("task_blocked", worker_team_id="team-1", used=0, limit=1)
    assert not _operator_unblock_available("task_blocked", worker_team_id="team-1", used=1, limit=1)
    assert not _operator_unblock_available("task_blocked", worker_team_id=None, used=0, limit=1)
    assert not _operator_unblock_available("token_budget_exhausted", worker_team_id="team-1", used=0, limit=1)
