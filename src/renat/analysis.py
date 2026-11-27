"""Static, non-executing analysis the planner can cite (generic; never names a fix).

- symbol index: top-level names defined by each local module
- unresolved imports: `from local.module import name` where the module does not define name,
  with the importer's role (test = read-only contract, app = editable) and close matches.
"""
from __future__ import annotations

import ast
import difflib
from pathlib import Path


def _module_map(tree: Path, files: list) -> dict:
    mods = {}
    for rel in files:
        if not rel.endswith(".py"):
            continue
        parts = rel[:-3].split("/")
        if parts[0] == "src":
            parts = parts[1:]
        if parts and parts[-1] == "__init__":
            parts = parts[:-1]
        if parts:
            mods[".".join(parts)] = rel
    return mods


def _defined(mod: ast.Module) -> set:
    names = set()
    for node in mod.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    names.add(t.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                names.add((a.asname or a.name).split(".")[0])
    return names


def analyse(tree: Path, files: list, editable_globs: list) -> str:
    import fnmatch
    mods = _module_map(tree, files)
    parsed, defined = {}, {}
    for name, rel in mods.items():
        try:
            parsed[rel] = ast.parse((tree / rel).read_text(encoding="utf-8"))
            defined[name] = _defined(parsed[rel])
        except (SyntaxError, UnicodeDecodeError) as e:
            defined[name] = set()
            parsed[rel] = None
    lines = ["Symbol index (top-level names per local module):"]
    for name in sorted(defined):
        lines.append(f"- {name} ({mods[name]}): {', '.join(sorted(defined[name])) or '(none)'}")
    issues = []
    for rel, mod in parsed.items():
        if mod is None:
            issues.append(f"- {rel}: SyntaxError (cannot parse)")
            continue
        role = "editable app code" if any(fnmatch.fnmatch(rel, g) for g in editable_globs) else "READ-ONLY (test/contract)"
        for node in ast.walk(mod):
            if isinstance(node, ast.ImportFrom) and node.module in defined and node.level == 0:
                for a in node.names:
                    if a.name != "*" and a.name not in defined[node.module] and f"{node.module}.{a.name}" not in defined:
                        close = difflib.get_close_matches(a.name, sorted(defined[node.module]), n=3, cutoff=0.3)
                        issues.append(f"- {rel} [{role}] line {node.lineno}: imports '{a.name}' from "
                                      f"{node.module}, which does not define it (close names: {close or 'none'})")
    lines.append("")
    lines.append("Unresolved local imports:" if issues else "Unresolved local imports: none found")
    lines += issues
    # who uses each defined name (helps decide which side of a mismatch is the contract)
    users = {}
    for rel, mod in parsed.items():
        if mod is None:
            continue
        for node in ast.walk(mod):
            if isinstance(node, ast.ImportFrom) and node.module in defined:
                for a in node.names:
                    users.setdefault(f"{node.module}.{a.name}", set()).add(rel)
    if users:
        lines.append("")
        lines.append("Importers of local names:")
        for k in sorted(users):
            lines.append(f"- {k}: {', '.join(sorted(users[k]))}")
    return "\n".join(lines)
