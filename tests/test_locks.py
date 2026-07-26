from asec.locks import acquire_lock, acquire_locks, expire_locks, list_locks, release_lock


def test_lock_acquire_conflict_release(conn):
    assert acquire_lock(conn, "workspace:.", "worker-a")
    assert not acquire_lock(conn, "workspace:.", "worker-b")
    assert len(list_locks(conn)) == 1
    assert release_lock(conn, "workspace:.", "worker-a")
    assert acquire_lock(conn, "workspace:.", "worker-b")


def test_lock_expiry_allows_reacquire(conn):
    assert acquire_lock(conn, "workspace:.", "worker-a", ttl_seconds=-1)
    assert expire_locks(conn) == 1
    assert acquire_lock(conn, "workspace:.", "worker-b")


def test_multi_lock_releases_partial_acquisition_on_conflict(conn):
    assert acquire_lock(conn, "workspace:b", "worker-a")
    assert not acquire_locks(conn, ["workspace:a", "workspace:b"], "worker-b")
    rows = list_locks(conn)
    assert [(row["key"], row["owner"]) for row in rows] == [("workspace:b", "worker-a")]
