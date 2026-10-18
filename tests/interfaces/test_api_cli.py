from asec.cli import build_parser


def test_api_serve_cli_is_registered():
    parser = build_parser()

    args = parser.parse_args(["api", "serve", "--host", "0.0.0.0", "--port", "8766", "--root", "/tmp/repo", "--auth-token", "secret"])

    assert args.func.__name__ == "cmd_api_serve"
    assert args.host == "0.0.0.0"
    assert args.port == 8766
    assert args.root == "/tmp/repo"
    assert args.auth_token == "secret"
    assert args.allow_local_control_routes is False


def test_api_serve_cli_can_explicitly_allow_local_control_routes():
    parser = build_parser()

    args = parser.parse_args(["api", "serve", "--host", "0.0.0.0", "--allow-local-control-routes"])

    assert args.allow_local_control_routes is True
