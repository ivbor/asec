from asec.cli import build_parser


def test_prompt_cli_is_registered():
    parser = build_parser()
    register_args = parser.parse_args( ["debug", "prompt", "register-seeds"])
    list_args = parser.parse_args( ["debug", "prompt", "list"])

    assert register_args.func.__name__ == "cmd_prompt_register"
    assert list_args.func.__name__ == "cmd_prompt_list"
