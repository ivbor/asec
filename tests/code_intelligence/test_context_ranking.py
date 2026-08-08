from asec.code_intelligence.context_ranking import rank_context


class TaskRow(dict):
    def __getitem__(self, key):
        return self.get(key)


def test_rank_context_prioritizes_task_terms_and_symbol_matches():
    task = TaskRow(title="Update context assembly", goal="Change assemble task behavior", owner_role="engineer")
    ranking = rank_context(
        task=task,
        owned_paths=["pkg"],
        selected_files=[
            {"path": "pkg/context_assembly.py"},
            {"path": "pkg/unrelated.py"},
        ],
        selected_symbols=[
            {
                "path": "pkg/context_assembly.py",
                "qualified_name": "assemble_task_context",
                "signature": "assemble_task_context(task_id: str)",
                "symbol_type": "function",
            },
            {
                "path": "pkg/unrelated.py",
                "qualified_name": "other",
                "signature": "other()",
                "symbol_type": "function",
            },
        ],
        symbol_descriptions={},
        dependency_edges=[{"source_path": "pkg/context_assembly.py"}],
        ownership_hints=[{"name": "Platform", "matched_paths": ["pkg/context_assembly.py"]}],
        unsupported_paths=[],
    )

    assert ranking["ranked_paths"][0]["path"] == "pkg/context_assembly.py"
    assert "task_term_in_path:context" in ranking["ranked_paths"][0]["reasons"]
    assert "symbol_match:assemble_task_context:task_term_in_symbol:assemble" in ranking["ranked_paths"][0]["reasons"]
    assert "dependency_source" in ranking["ranked_paths"][0]["reasons"]
    assert "ownership_hint_match:Platform" in ranking["ranked_paths"][0]["reasons"]
    assert ranking["ranked_symbols"][0]["qualified_name"] == "assemble_task_context"
    assert ranking["ranked_symbols"][0]["rank"] == 1
