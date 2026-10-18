from asec.tools.permissions import classify_tool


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


def test_credential_access_requires_approval():
    decision = classify_tool("command", {"command": "print secret-token"})
    assert decision.permission_class == "credential_access"
    assert decision.approval_required


def test_git_branching_requires_approval():
    decision = classify_tool("command", {"command": "git checkout -b feature/tool-executor"})
    assert decision.permission_class == "git_branching"
    assert decision.approval_required


def test_git_merge_requires_approval():
    decision = classify_tool("command", {"command": "git merge feature/tool-executor"})
    assert decision.permission_class == "git_merge"
    assert decision.approval_required


def test_deployment_requires_approval():
    decision = classify_tool("command", {"command": "npm run deploy"})
    assert decision.permission_class == "deployment"
    assert decision.approval_required


def test_browser_automation_requires_approval():
    decision = classify_tool("browser_automation", {"route": "/", "viewports": [375]})
    assert decision.permission_class == "browser_automation"
    assert decision.approval_required


def test_frontend_plan_is_read_only():
    decision = classify_tool("frontend_plan", {"plan_name": "pixel-perfect-analysis"})
    assert decision.permission_class == "read_only"
    assert not decision.approval_required


def test_visual_analysis_is_read_only():
    decision = classify_tool("visual_analysis", {"images": [{"kind": "reference_image", "path": "reference.png"}]})
    assert decision.permission_class == "read_only"
    assert not decision.approval_required


def test_destructive_is_denied_by_default():
    decision = classify_tool("command", {"command": "rm -rf .asec"})
    assert decision.permission_class == "destructive"
    assert decision.denied
