from __future__ import annotations

import ast
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parents[2] / "app"
MESSAGING_ROOT = APP_ROOT / "modules" / "messaging"
ALLOWED_PROVIDER_DIR = MESSAGING_ROOT / "providers"
FORBIDDEN_SNIPPETS = ("graph.facebook.com",)
FORBIDDEN_PROVIDER_MODULES = (
    "app.modules.messaging.providers",
    "modules.messaging.providers",
    "app.modules.messaging.providers.whatsapp",
    "modules.messaging.providers.whatsapp",
    "app.modules.messaging.providers.fake",
    "modules.messaging.providers.fake",
    "app.modules.messaging.providers.base",
    "modules.messaging.providers.base",
)


def _is_under(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _iter_python_files() -> list[Path]:
    return [path for path in APP_ROOT.rglob("*.py") if path.is_file()]


def _imported_modules(tree: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            names.append(module)
            names.extend(f"{module}.{alias.name}" if module else alias.name for alias in node.names)
    return names


def test_whatsapp_provider_and_graph_host_stay_inside_providers() -> None:
    violations: list[str] = []
    for path in _iter_python_files():
        if _is_under(path, ALLOWED_PROVIDER_DIR):
            continue
        source = path.read_text(encoding="utf-8")
        for snippet in FORBIDDEN_SNIPPETS:
            if snippet in source:
                violations.append(f"{path}: contains {snippet}")
        tree = ast.parse(source, filename=str(path))
        imported = _imported_modules(tree)
        inside_messaging = _is_under(path, MESSAGING_ROOT)
        for name in imported:
            if name.endswith("providers.whatsapp") or name.endswith("providers.fake"):
                violations.append(f"{path}: imports {name}")
            if not inside_messaging and (
                name in FORBIDDEN_PROVIDER_MODULES
                or name.startswith("app.modules.messaging.providers")
                or name.startswith("modules.messaging.providers")
            ):
                violations.append(f"{path}: imports provider {name}")
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                if module.endswith("providers") and any(
                    alias.name in {"whatsapp", "fake"} for alias in node.names
                ):
                    violations.append(f"{path}: imports provider submodule from {module}")
    assert violations == []
