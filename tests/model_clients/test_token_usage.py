from asec.model_clients.token_usage import estimate_token_usage, token_usage_or_estimate


def test_estimate_token_usage_is_deterministic_for_text_and_json():
    assert estimate_token_usage("12345", {"ok": True}) == {
        "prompt_tokens": 2,
        "completion_tokens": 3,
        "total_tokens": 5,
    }


def test_token_usage_or_estimate_preserves_provider_usage():
    usage = {"input_tokens": 12, "output_tokens": 7, "total_tokens": 19}

    assert token_usage_or_estimate(usage, prompt="ignored", output="ignored") == (usage, "provider")


def test_empty_payloads_have_zero_estimated_tokens():
    assert estimate_token_usage(None, "") == {
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
    }
