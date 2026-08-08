from asec.tools.locks import acquire_lock, acquire_locks, expire_locks, list_locks, release_lock
from asec.tracing import list_trace_events


def test_lock_acquire_conflict_release(conn):
    assert acquire_lock(conn, "workspace:.", "worker-a")
    assert not acquire_lock(conn, "workspace:.", "worker-b")
    assert len(list_locks(conn)) == 1
    assert release_lock(conn, "workspace:.", "worker-a")
    assert acquire_lock(conn, "workspace:.", "worker-b")
    traces = list_trace_events(conn)
    assert [trace["event_type"] for trace in traces] == [
        "lock.acquired",
        "lock.acquire.failed",
        "lock.released",
        "lock.acquired",
    ]
    assert [trace["lock_id"] for trace in traces] == ["workspace:."] * 4
    assert traces[1]["metadata"]["reason"] == "lock already held"


def test_lock_expiry_allows_reacquire(conn):
    assert acquire_lock(conn, "workspace:.", "worker-a", ttl_seconds=-1)
    assert expire_locks(conn) == 1
    assert acquire_lock(conn, "workspace:.", "worker-b")


def test_multi_lock_releases_partial_acquisition_on_conflict(conn):
    assert acquire_lock(conn, "workspace:b", "worker-a")
    assert not acquire_locks(conn, ["workspace:a", "workspace:b"], "worker-b")
    rows = list_locks(conn)
    assert [(row["key"], row["owner"]) for row in rows] == [("workspace:b", "worker-a")]
    traces = list_trace_events(conn)
    assert [trace["event_type"] for trace in traces] == [
        "lock.acquired",
        "lock.acquired",
        "lock.acquire.failed",
        "lock.released",
    ]
    assert traces[1]["metadata"]["lock_key"] == "workspace:a"
    assert traces[2]["metadata"]["lock_key"] == "workspace:b"
    assert traces[3]["metadata"]["lock_key"] == "workspace:a"
