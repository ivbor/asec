from types import SimpleNamespace

from asec.graph.main import tick as tick_module


class CommitTrackingConnection:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def test_main_loop_commits_each_tick(monkeypatch):
    connection = CommitTrackingConnection()
    monkeypatch.setattr(
        tick_module,
        "run_main_tick",
        lambda conn, config, **kwargs: SimpleNamespace(status="succeeded"),
    )

    results = tick_module.run_main_loop(
        connection,
        config=object(),
        interval_seconds=0.001,
        max_ticks=2,
    )

    assert len(results) == 2
    assert connection.commits == 2
    assert connection.rollbacks == 0
