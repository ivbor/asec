from asec.monitoring.audit import list_events, record_event


def test_audit_event_is_recorded(conn, config):
    event_id = record_event(
        conn,
        config,
        actor="tester",
        event_type="thing.happened",
        target_type="thing",
        target_id="1",
        metadata={"ok": True},
    )
    events = list_events(conn)
    assert events[0]["id"] == event_id
    assert events[0]["actor"] == "tester"

