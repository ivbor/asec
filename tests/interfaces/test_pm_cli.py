from asec.cli import build_parser


def test_pm_cli_is_registered():
    parser = build_parser()
    ask_args = parser.parse_args( ["debug", "pm", "ask", "--project-id", "project-1", "--limit", "2"])
    record_args = parser.parse_args(
        [
            "debug",
            "pm",
            "record",
            "--project-id",
            "project-1",
            "--question",
            "Who uses this?",
            "--answer",
            "Operators",
        ]
    )
    answer_args = parser.parse_args( ["debug", "pm", "answer", "turn-1", "--answer", "Operators"])
    list_args = parser.parse_args( ["debug", "pm", "list", "--project-id", "project-1"])

    assert ask_args.func.__name__ == "cmd_pm_ask"
    assert ask_args.project_id == "project-1"
    assert ask_args.limit == 2
    assert record_args.func.__name__ == "cmd_pm_record"
    assert record_args.question == "Who uses this?"
    assert record_args.answer == "Operators"
    assert answer_args.func.__name__ == "cmd_pm_answer"
    assert answer_args.turn_id == "turn-1"
    assert list_args.func.__name__ == "cmd_pm_list"
    assert list_args.project_id == "project-1"
