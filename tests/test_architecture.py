"""Inner layers must not import outer ones."""

import ast
from pathlib import Path

import bookshop

ROOT = Path(bookshop.__file__).parent
ALLOWED = {
    "domain": {"domain"},
    "application": {"application", "domain"},
    "infrastructure": {"infrastructure", "application", "domain"},
    "api": {"api", "application", "domain"},
}


def test_layers_only_import_inwards() -> None:
    checked, wrong = 0, []
    for layer, allowed in ALLOWED.items():
        for path in (ROOT / layer).rglob("*.py"):
            checked += 1
            for node in ast.walk(ast.parse(path.read_text("utf-8"))):
                if isinstance(node, ast.ImportFrom):
                    assert node.level == 0, f"{path.name}: use absolute imports"
                    names = [f"{node.module}.{alias.name}" for alias in node.names]
                elif isinstance(node, ast.Import):
                    names = [alias.name for alias in node.names]
                else:
                    continue
                for name in names:
                    parts = name.split(".")
                    if parts[0] == "bookshop" and parts[1] not in allowed:
                        wrong.append(f"{layer}/{path.name} imports {name}")
    assert checked > 10  # a check that looked at nothing must not pass
    assert wrong == []
