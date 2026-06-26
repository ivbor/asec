from asec.prompts import list_prompts, register_prompt_seeds


def test_prompt_seeds_register_as_seed(conn, config):
    ids = register_prompt_seeds(conn, config)
    rows = list_prompts(conn)
    assert ids
    assert rows[0]["status"] == "draft"
    assert rows[0]["role"] == "project_manager"
    assert rows[0]["version"] == "pm-v1"
    assert rows[0]["evaluation_status"] == "static_passed"
