from __future__ import annotations

import argparse
from typing import Any

from asec.interfaces.api import metadata
from asec.interfaces.api import routes as api_routes
from asec.interfaces.cli.registry import register_debug_namespace_commands, register_public_commands


def _terminal_cli_commands(parser: argparse.ArgumentParser) -> set[tuple[str, ...]]:
    commands: set[tuple[str, ...]] = set()

    def walk(current: argparse.ArgumentParser, prefix: tuple[str, ...]) -> None:
        subparsers = [
            action
            for action in current._actions
            if isinstance(action, argparse._SubParsersAction)
        ]
        if not subparsers:
            return
        for action in subparsers:
            for name, subparser in action.choices.items():
                child_prefix = (*prefix, name)
                if subparser.get_default("func") is not None:
                    commands.add(child_prefix)
                walk(subparser, child_prefix)

    walk(parser, ())
    return commands


def _terminal_cli_parsers(parser: argparse.ArgumentParser) -> dict[tuple[str, ...], argparse.ArgumentParser]:
    parsers: dict[tuple[str, ...], argparse.ArgumentParser] = {}

    def walk(current: argparse.ArgumentParser, prefix: tuple[str, ...]) -> None:
        subparsers = [
            action
            for action in current._actions
            if isinstance(action, argparse._SubParsersAction)
        ]
        if not subparsers:
            return
        for action in subparsers:
            for name, subparser in action.choices.items():
                child_prefix = (*prefix, name)
                if subparser.get_default("func") is not None:
                    parsers[child_prefix] = subparser
                walk(subparser, child_prefix)

    walk(parser, ())
    return parsers


def _public_cli_commands() -> set[tuple[str, ...]]:
    parser = argparse.ArgumentParser(prog="asec")
    sub = parser.add_subparsers()
    register_public_commands(sub)
    return _terminal_cli_commands(parser)


def _public_cli_parsers() -> dict[tuple[str, ...], argparse.ArgumentParser]:
    parser = argparse.ArgumentParser(prog="asec")
    sub = parser.add_subparsers()
    register_public_commands(sub)
    return _terminal_cli_parsers(parser)


def _debug_cli_commands() -> set[tuple[str, ...]]:
    parser = argparse.ArgumentParser(prog="asec")
    sub = parser.add_subparsers()
    register_debug_namespace_commands(sub)
    return _terminal_cli_commands(parser)


CLI_TO_API_FIELD_ALIASES = {
    "acceptance": "acceptance_criteria",
    "acceptance_criterion": "acceptance_criteria",
    "alternative": "alternatives_considered",
    "api_boundary": "api_boundaries",
    "assumption": "assumptions",
    "capability": "capabilities",
    "compatibility_json": "compatibility",
    "consequence": "consequences",
    "data": "data_model_expectations",
    "dependency": "dependencies",
    "deployment_assumption": "deployment_assumptions",
    "finding": "findings",
    "integration": "integrations",
    "interface": "interfaces",
    "interval": "interval_seconds",
    "nfr": "non_functional_requirements",
    "observability_assumption": "observability_assumptions",
    "open_question": "open_questions",
    "owned_path": "owned_paths",
    "required_capability": "required_capabilities",
    "required_change": "required_changes",
    "requirement": "confirmed_requirements",
    "responsibility": "responsibilities",
    "risk": "risks",
    "risk_note": "risk_notes",
    "security_assumption": "security_assumptions",
    "target_user": "target_users",
    "test": "test_expectations",
    "test_expectation": "test_expectations",
    "workflow": "core_workflows",
}

COMMAND_CLI_TO_API_FIELD_ALIASES = {
    ("architecture", "package", "create"): {
        "integration": "integration_list",
    },
}

IGNORED_CLI_FIELDS = {
    # Deprecated CLI compatibility flag. API behavior is explicit through
    # dispatch_workers and execute_planning_models.
    "execute_model",
}


def _api_field_for(command: tuple[str, ...], action: argparse.Action) -> str:
    command_aliases = COMMAND_CLI_TO_API_FIELD_ALIASES.get(command, {})
    return command_aliases.get(action.dest, CLI_TO_API_FIELD_ALIASES.get(action.dest, action.dest))


def _endpoint_for(command: tuple[str, ...]) -> metadata.ApiEndpoint:
    endpoint = next((endpoint for endpoint in metadata.ENDPOINTS if endpoint.cli_command == command), None)
    assert endpoint is not None, command
    return endpoint


def _path_params(path: str) -> set[str]:
    return {
        part[1:-1]
        for part in path.split("/")
        if part.startswith("<") and part.endswith(">")
    }


def _cli_actions(parser: argparse.ArgumentParser) -> list[argparse.Action]:
    return [
        action
        for action in parser._actions
        if action.dest != "help" and action.dest not in IGNORED_CLI_FIELDS
    ]


def _schema_properties(schema: dict[str, Any] | None) -> dict[str, Any]:
    if not schema:
        return {}
    return schema.get("properties", {})


def _query_parameters(endpoint: metadata.ApiEndpoint) -> dict[str, metadata.ApiParameter]:
    return {
        parameter.name: parameter
        for parameter in endpoint.query_parameters
        if parameter.location == "query"
    }


def test_api_public_cli_parity_manifest_covers_all_public_commands():
    expected = set(metadata.PUBLIC_CLI_API_PARITY) | set(metadata.PUBLIC_CLI_API_EXCEPTIONS)

    assert _public_cli_commands() == expected
    assert all(not route.startswith("POST /debug") for route in metadata.PUBLIC_CLI_API_PARITY.values())


def test_api_debug_cli_parity_is_separated_from_public_manifest():
    debug_commands = _debug_cli_commands()

    assert debug_commands
    assert all(command[:1] == ("debug",) for command in debug_commands)
    assert metadata.DEBUG_CLI_API_PARITY["endpoint"] == "POST /debug/cli"


def test_api_route_table_matches_endpoint_metadata():
    route_patterns = {(route.method, route.path) for route in api_routes.ROUTES}
    endpoint_patterns = {(endpoint.method, endpoint.path) for endpoint in metadata.ENDPOINTS}

    assert route_patterns == endpoint_patterns
    assert not {path for _, path in route_patterns if "/objectives/" in path}


def test_api_local_control_routes_are_declared_in_endpoint_metadata():
    local_control = set(metadata.local_control_route_patterns())

    assert local_control == {
        ("POST", "/debug/cli"),
        ("POST", "/a2a/v1/tasks/<task_id>/complete"),
    }
    assert local_control <= {(route.method, route.path) for route in api_routes.ROUTES}


def test_api_post_schemas_cover_public_cli_arguments():
    public_parsers = _public_cli_parsers()

    for command in sorted(metadata.PUBLIC_CLI_API_PARITY):
        endpoint = _endpoint_for(command)
        if endpoint.method != "POST":
            continue
        properties = _schema_properties(endpoint.request_schema)
        required = set((endpoint.request_schema or {}).get("required", []))
        path_params = _path_params(endpoint.path)

        for action in _cli_actions(public_parsers[command]):
            field = _api_field_for(command, action)
            assert field in properties or field in path_params, f"{' '.join(command)} missing {field}"
            if action.required or not action.option_strings:
                assert field in required or field in path_params, f"{' '.join(command)} does not require {field}"
            if action.choices and field in properties:
                assert set(properties[field].get("enum", [])) == set(action.choices), f"{' '.join(command)} choices for {field}"


def test_api_get_parameters_cover_public_cli_arguments():
    public_parsers = _public_cli_parsers()

    for command in sorted(metadata.PUBLIC_CLI_API_PARITY):
        endpoint = _endpoint_for(command)
        if endpoint.method != "GET":
            continue
        query_parameters = _query_parameters(endpoint)
        path_params = _path_params(endpoint.path)

        for action in _cli_actions(public_parsers[command]):
            field = _api_field_for(command, action)
            assert field in query_parameters or field in path_params, f"{' '.join(command)} missing {field}"
            if action.required or not action.option_strings:
                assert field in path_params or query_parameters[field].required, f"{' '.join(command)} does not require {field}"
            if action.choices and field in query_parameters:
                assert set(query_parameters[field].schema.get("enum", [])) == set(action.choices), f"{' '.join(command)} choices for {field}"
