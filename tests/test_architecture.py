"""Testes de fronteira arquitetural.

Garantem a regra de dependência: camadas internas não importam camadas externas.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import factoring_automation

PACKAGE_ROOT = Path(factoring_automation.__file__).parent
PKG = "factoring_automation"

# camada -> camadas que ela NÃO pode importar
FORBIDDEN_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    "domain": ("core", "application", "infrastructure", "integrations", "presentation"),
    "application": ("infrastructure", "integrations", "presentation"),
    "utils": ("domain", "application", "infrastructure", "integrations", "presentation"),
}


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


@pytest.mark.parametrize("layer", sorted(FORBIDDEN_DEPENDENCIES))
def test_layer_respects_dependency_rule(layer: str) -> None:
    forbidden = tuple(f"{PKG}.{name}" for name in FORBIDDEN_DEPENDENCIES[layer])
    violations = [
        f"{path.relative_to(PACKAGE_ROOT)} -> {module}"
        for path in (PACKAGE_ROOT / layer).rglob("*.py")
        for module in _imported_modules(path)
        if module.startswith(forbidden)
    ]

    assert not violations, "Violações da regra de dependência:\n" + "\n".join(violations)
