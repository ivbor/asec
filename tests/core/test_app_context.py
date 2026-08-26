from asec.runtime.app import create_app
from asec.runtime.module import Config, create_runtime
from asec.interfaces.cli import build_parser, main


def test_debug_namespace_forwards_to_existing_command():
    parser = build_parser()
    args = parser.parse_args(["debug", "database", "status"])

    assert args.func.__name__ == "cmd_database_status"


def test_debug_namespace_exposes_detailed_command_tree():
    parser = build_parser()
    args = parser.parse_args(["debug", "worker", "dispatch", "show", "dispatch-1"])

    assert args.func.__name__ == "cmd_worker_dispatch_show"
    assert args.sprint_worker_run_id == "dispatch-1"


def test_create_app_uses_root_config(tmp_path):
    app = create_app(str(tmp_path))

    assert app.config.root == tmp_path.resolve()


def test_runtime_module_exposes_app_context(tmp_path):
    app = create_runtime(str(tmp_path))

    assert isinstance(app.config, Config)
    assert app.config.root == tmp_path.resolve()


def test_app_connection_context_closes_database_connection(tmp_path):
    app = create_app(str(tmp_path))
    app.init_storage()

    with app.connect() as conn:
        conn.execute("SELECT 1").fetchone()

    try:
        conn.execute("SELECT 1")
    except Exception as exc:
        assert type(exc).__name__ == "ProgrammingError"
    else:
        raise AssertionError("runtime connection remained open after context exit")


def test_cli_interface_exports_existing_parser():
    parser = build_parser()
    args = parser.parse_args(["debug", "database", "status"])

    assert args.func.__name__ == "cmd_database_status"
    assert callable(main)
