from __future__ import annotations

import ast
from pathlib import Path

from .base import DependencyEdge, ExtractedSymbol, ExtractedSymbolDescription, LanguageDetection


class PythonAdapter:
    name = "python_ast"
    language = "python"
    manifest_names = ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt")

    def supports_file(self, path: Path, repo_root: Path | None = None) -> bool:
        return path.suffix == ".py"

    def detect_file(self, path: Path, repo_root: Path | None = None) -> LanguageDetection:
        relative = _relative_path(path, repo_root)
        if not self.supports_file(path, repo_root):
            return LanguageDetection(
                language="unknown",
                adapter_name=None,
                supported=False,
                detection_strength="unsupported",
                reason="unsupported file extension",
                path=relative,
            )
        return LanguageDetection(
            language=self.language,
            adapter_name=self.name,
            supported=True,
            detection_strength="exact",
            reason="matched .py extension",
            path=relative,
        )

    def detect_project(self, repo_root: Path) -> LanguageDetection | None:
        manifests = [name for name in self.manifest_names if (repo_root / name).exists()]
        if not manifests:
            return None
        return LanguageDetection(
            language=self.language,
            adapter_name=self.name,
            supported=True,
            detection_strength="manifest",
            reason="matched Python project manifest",
            manifest_paths=manifests,
        )

    def extract_symbols(self, path: Path, content: str) -> list[ExtractedSymbol]:
        tree = ast.parse(content, filename=str(path))
        lines = content.splitlines()
        symbols: list[ExtractedSymbol] = []
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                symbols.append(_class_symbol(node, lines))
                symbols.extend(_class_member_symbols(node, lines))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                symbols.append(_function_symbol(node, lines, qualified_name=node.name, parent_qualified_name=None))
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                symbols.extend(_assignment_symbols(node, lines))
        return symbols

    def extract_dependencies(self, path: Path, content: str, *, source_path: str) -> list[DependencyEdge]:
        tree = ast.parse(content, filename=str(path))
        edges: list[DependencyEdge] = []
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    edges.append(_dependency_edge(source_path, alias.name))
            elif isinstance(node, ast.ImportFrom):
                target = _import_from_target(node)
                if target is not None:
                    edges.append(_dependency_edge(source_path, target))
        return edges


def _relative_path(path: Path, repo_root: Path | None) -> str:
    if repo_root is None:
        return str(path)
    try:
        return str(path.relative_to(repo_root))
    except ValueError:
        return str(path)


def _class_symbol(node: ast.ClassDef, lines: list[str]) -> ExtractedSymbol:
    return ExtractedSymbol(
        symbol_type="class",
        name=node.name,
        qualified_name=node.name,
        signature=f"class {node.name}",
        line_start=node.lineno,
        line_end=node.end_lineno,
        visibility=_visibility(node.name),
        descriptions=_symbol_descriptions(node, lines),
    )


def _class_member_symbols(node: ast.ClassDef, lines: list[str]) -> list[ExtractedSymbol]:
    symbols: list[ExtractedSymbol] = []
    for child in node.body:
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(
                _function_symbol(
                    child,
                    lines,
                    qualified_name=f"{node.name}.{child.name}",
                    parent_qualified_name=node.name,
                )
            )
        elif isinstance(child, (ast.Assign, ast.AnnAssign)):
            symbols.extend(_assignment_symbols(child, lines, parent_qualified_name=node.name))
    return symbols


def _function_symbol(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    lines: list[str],
    *,
    qualified_name: str,
    parent_qualified_name: str | None,
) -> ExtractedSymbol:
    prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return ExtractedSymbol(
        symbol_type="method" if parent_qualified_name else "function",
        name=node.name,
        qualified_name=qualified_name,
        signature=f"{prefix} {node.name}({_signature_args(node.args)})",
        line_start=node.lineno,
        line_end=node.end_lineno,
        visibility=_visibility(node.name),
        parent_qualified_name=parent_qualified_name,
        descriptions=_symbol_descriptions(node, lines),
    )


def _assignment_symbols(
    node: ast.Assign | ast.AnnAssign,
    lines: list[str],
    *,
    parent_qualified_name: str | None = None,
) -> list[ExtractedSymbol]:
    names = _assigned_names(node)
    symbols: list[ExtractedSymbol] = []
    for name in names:
        symbols.append(
            ExtractedSymbol(
                symbol_type="constant" if name.isupper() else "variable",
                name=name,
                qualified_name=f"{parent_qualified_name}.{name}" if parent_qualified_name else name,
                signature=name,
                line_start=node.lineno,
                line_end=node.end_lineno,
                visibility=_visibility(name),
                parent_qualified_name=parent_qualified_name,
                descriptions=[*_leading_comment_descriptions(node, lines), *_assignment_metadata_descriptions(node)],
            )
        )
    return symbols


def _assigned_names(node: ast.Assign | ast.AnnAssign) -> list[str]:
    targets = node.targets if isinstance(node, ast.Assign) else [node.target]
    names: list[str] = []
    for target in targets:
        if isinstance(target, ast.Name):
            names.append(target.id)
    return names


def _signature_args(args: ast.arguments) -> str:
    return ast.unparse(args)


def _visibility(name: str) -> str:
    return "private" if name.startswith("_") else "public"


def _symbol_descriptions(
    node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef,
    lines: list[str],
) -> list[ExtractedSymbolDescription]:
    descriptions = [*_docstring_descriptions(node), *_leading_comment_descriptions(node, lines)]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        descriptions.extend(_function_metadata_descriptions(node))
    return descriptions


def _docstring_descriptions(node: ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) -> list[ExtractedSymbolDescription]:
    docstring = ast.get_docstring(node, clean=True)
    if not docstring:
        return []
    return [
        ExtractedSymbolDescription(
            description=docstring,
            source_type="docstring",
            source_quality="formal",
            metadata={"line": str(node.body[0].lineno) if node.body else str(node.lineno)},
        )
    ]


def _leading_comment_descriptions(node: ast.AST, lines: list[str]) -> list[ExtractedSymbolDescription]:
    if not hasattr(node, "lineno"):
        return []
    comment_lines: list[tuple[int, str]] = []
    line_index = node.lineno - 2
    while line_index >= 0:
        raw_line = lines[line_index]
        stripped = raw_line.strip()
        if not stripped:
            break
        if not stripped.startswith("#"):
            break
        comment_lines.append((line_index + 1, stripped[1:].strip()))
        line_index -= 1
    comment_lines.reverse()
    description = "\n".join(text for _, text in comment_lines if text)
    if not description:
        return []
    return [
        ExtractedSymbolDescription(
            description=description,
            source_type="comment",
            source_quality="conventional",
            metadata={"line_start": str(comment_lines[0][0]), "line_end": str(comment_lines[-1][0])},
        )
    ]


def _function_metadata_descriptions(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[ExtractedSymbolDescription]:
    metadata: dict[str, str] = {}
    parameters = _annotated_parameters(node.args)
    if parameters:
        metadata["parameters"] = ", ".join(parameters)
    if node.returns is not None:
        metadata["return_annotation"] = ast.unparse(node.returns)
    if not metadata:
        return []
    return [
        ExtractedSymbolDescription(
            description="Deterministic function metadata extracted from syntax.",
            source_type="metadata",
            source_quality="extracted",
            metadata=metadata,
        )
    ]


def _annotated_parameters(args: ast.arguments) -> list[str]:
    annotated: list[str] = []
    positional_defaults = [None] * (len(args.posonlyargs) + len(args.args) - len(args.defaults)) + list(args.defaults)
    for arg, default in zip([*args.posonlyargs, *args.args], positional_defaults, strict=True):
        annotated.extend(_parameter_metadata(arg, default=default, prefix=""))
    if args.vararg is not None:
        annotated.extend(_parameter_metadata(args.vararg, default=None, prefix="*"))
    keyword_defaults = [*args.kw_defaults]
    for arg, default in zip(args.kwonlyargs, keyword_defaults, strict=True):
        annotated.extend(_parameter_metadata(arg, default=default, prefix=""))
    if args.kwarg is not None:
        annotated.extend(_parameter_metadata(args.kwarg, default=None, prefix="**"))
    return annotated


def _parameter_metadata(arg: ast.arg, *, default: ast.AST | None, prefix: str) -> list[str]:
    if arg.annotation is None and default is None:
        return []
    pieces = [f"{prefix}{arg.arg}"]
    if arg.annotation is not None:
        pieces.append(f": {ast.unparse(arg.annotation)}")
    if default is not None:
        pieces.append(f" = {_value_shape(default)}")
    return ["".join(pieces)]


def _assignment_metadata_descriptions(node: ast.Assign | ast.AnnAssign) -> list[ExtractedSymbolDescription]:
    metadata: dict[str, str] = {}
    if isinstance(node, ast.AnnAssign):
        metadata["annotation"] = ast.unparse(node.annotation)
        if node.value is not None:
            metadata["value_shape"] = _value_shape(node.value)
    elif node.value is not None:
        metadata["value_shape"] = _value_shape(node.value)
    if not metadata:
        return []
    return [
        ExtractedSymbolDescription(
            description="Deterministic assignment metadata extracted from syntax.",
            source_type="metadata",
            source_quality="extracted",
            metadata=metadata,
        )
    ]


def _value_shape(node: ast.AST) -> str:
    if isinstance(node, ast.Constant):
        return f"literal:{type(node.value).__name__}"
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return f"{type(node).__name__.lower()}:len={len(node.elts)}"
    if isinstance(node, ast.Dict):
        return f"dict:len={len(node.keys)}"
    if isinstance(node, ast.Call):
        return "call"
    if isinstance(node, ast.BinOp):
        return "binary_operation"
    if isinstance(node, ast.JoinedStr):
        return "f_string"
    if isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
        return "comprehension"
    return "expression"


def _dependency_edge(source_path: str, target: str) -> DependencyEdge:
    return DependencyEdge(
        source_path=source_path,
        target=target,
        target_path=None,
        dependency_type="import",
        is_resolved=False,
        language=PythonAdapter.language,
    )


def _import_from_target(node: ast.ImportFrom) -> str | None:
    prefix = "." * node.level
    if node.module:
        return f"{prefix}{node.module}"
    if node.names:
        return f"{prefix}{node.names[0].name}"
    return None
