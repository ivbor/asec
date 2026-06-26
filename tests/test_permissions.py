from asec.permissions import classify_tool


def test_read_only_tool_classifies_read_only():
    decision = classify_tool("read_file", {"path": "README.md"})
    assert decision.permission_class == "read_only"
    assert not decision.approval_required


def test_dependency_install_requires_approval():
    decision = classify_tool("command", {"command": "pip install requests"})
    assert decision.permission_class == "dependency_install"
    assert decision.approval_required


def test_network_requires_approval():
    decision = classify_tool("command", {"command": "curl https://example.com"})
    assert decision.permission_class == "network_access"
    assert decision.approval_required


def test_destructive_is_denied_by_default():
    decision = classify_tool("command", {"command": "rm -rf .asec"})
    assert decision.permission_class == "destructive"
    assert decision.denied

