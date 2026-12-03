from __future__ import annotations

from tests.product.test_live_benchmark_task_execution import (
    _live_benchmark_budget_stop_reason,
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
