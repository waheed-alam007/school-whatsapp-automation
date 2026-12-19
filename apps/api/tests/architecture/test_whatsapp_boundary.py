from __future__ import annotations

import ast
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[2] / "app"
ALLOWED_PROVIDER_DIR = APP_ROOT / "modules" / "messaging" / "providers"
FORBIDDEN_SNIPPETS = ("graph.facebook.com",)
FORBIDDEN_MODULES = (
    "app.modules.messaging.providers.whatsapp",
    "modules.messaging.providers.whatsapp",
)


def _is_allowed(path: Path) -> bool:
    try:
        path.resolve().relative_to(ALLOWED_PROVIDER_DIR.resolve())
        return True
    except ValueError:
        return False


def _iter_python_files() -> list[Path]:
    return [path for path in APP_ROOT.rglob("*.py") if path.is_file()]


def test_whatsapp_provider_and_graph_host_stay_inside_providers() -> None:
    violations: list[str] = []
    for path in _iter_python_files():
        if _is_allowed(path):
            continue
        source = path.read_text(encoding="utf-8")
        for snippet in FORBIDDEN_SNIPPETS:
            if snippet in source:
                violations.append(f"{path}: contains {snippet}")
        tree = ast.parse(source, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name in FORBIDDEN_MODULES or alias.name.endswith(
                        "providers.whatsapp"
                    ):
                        violations.append(f"{path}: imports {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module in FORBIDDEN_MODULES or module.endswith("providers.whatsapp"):
                    violations.append(f"{path}: imports from {module}")
                if module.endswith("providers") and any(
                    alias.name == "whatsapp" for alias in node.names
                ):
                    violations.append(f"{path}: imports whatsapp from {module}")
    assert violations == []
