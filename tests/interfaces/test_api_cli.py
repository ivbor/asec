from asec.cli import build_parser


def test_api_serve_cli_is_registered():
    parser = build_parser()

    args = parser.parse_args(["api", "serve", "--host", "0.0.0.0", "--port", "8766", "--root", "/tmp/repo"])

    assert args.func.__name__ == "cmd_api_serve"
    assert args.host == "0.0.0.0"
    assert args.port == 8766
    assert args.root == "/tmp/repo"
