from widget_status import format_status


def test_inactive_widget_status_is_inactive():
    assert format_status(False) == "INACTIVE"


def test_active_widget_status_remains_active():
    assert format_status(True) == "ACTIVE"
