"""Deeper static checks on the KING_SELF source.

Goes beyond a linter: builds the import graph from main.py, finds attributes
used on module-level singletons that the class never defines, and checks that
every callback_data a panel emits has a handler that will see it.
"""
from __future__ import annotations

import ast
import pathlib
import re

ROOT = pathlib.Path("src/KING_SELF")
ENTRY = "main.py"


# --------------------------------------------------------------------------
# indexing
# --------------------------------------------------------------------------
def mod_name(path: pathlib.Path) -> str:
    rel = path.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


files: dict[str, pathlib.Path] = {}
trees: dict[str, ast.Module] = {}
for p in sorted(ROOT.rglob("*.py")):
    m = mod_name(p)
    files[m] = p
    try:
        trees[m] = ast.parse(p.read_text(encoding="utf-8"))
    except SyntaxError as exc:
        print(f"SYNTAX ERROR {m}:{exc.lineno}: {exc.msg}")


def imports_of(tree: ast.Module) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                out.add(a.name)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            out.add(node.module)
            for a in node.names:
                out.add(f"{node.module}.{a.name}")
    return out


# --------------------------------------------------------------------------
# reachability from main.py
# --------------------------------------------------------------------------
reachable: set[str] = set()
stack = [mod_name(ROOT / ENTRY)]
while stack:
    cur = stack.pop()
    if cur in reachable or cur not in trees:
        continue
    reachable.add(cur)
    for target in imports_of(trees[cur]):
        if target in trees:
            stack.append(target)

print("reachable modules from main.py:")
for m in sorted(reachable):
    print(f"  {m}")
print()

dead = sorted(set(trees) - reachable)
print("NOT reachable from main.py (dead code unless imported dynamically):")
for m in dead:
    print(f"  {m}")
print()


# --------------------------------------------------------------------------
# class members, including annotated assignments
# --------------------------------------------------------------------------
class_members: dict[str, set[str]] = {}
class_base: dict[str, str] = {}
for m, tree in trees.items():
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            members: set[str] = set()
            for c in node.body:
                if isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    members.add(c.name)
                elif isinstance(c, ast.Assign):
                    for t in c.targets:
                        if isinstance(t, ast.Name):
                            members.add(t.id)
                elif isinstance(c, ast.AnnAssign) and isinstance(c.target, ast.Name):
                    members.add(c.target.id)
            class_members.setdefault(node.name, set()).update(members)
            for b in node.bases:
                if isinstance(b, ast.Name):
                    class_base[node.name] = b.id


def all_members(cls: str, seen: set[str] | None = None) -> set[str]:
    seen = seen or set()
    if cls in seen or cls not in class_members:
        return set()
    seen.add(cls)
    out = set(class_members[cls])
    out |= all_members(class_base.get(cls, ""), seen)
    return out


# module-level singletons: name -> class
singletons: dict[str, str] = {}
for m, tree in trees.items():
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            fn = node.value.func
            if isinstance(fn, ast.Name) and fn.id in class_members:
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        singletons[t.id] = fn.id
        elif isinstance(node, ast.AnnAssign) and isinstance(node.value, ast.Call):
            fn = node.value.func
            if isinstance(fn, ast.Name) and fn.id in class_members:
                if isinstance(node.target, ast.Name):
                    singletons[node.target.id] = fn.id

print("singletons:", singletons)
print()

print("=== attributes used on a singleton that its class never defines ===")
for name, cls in sorted(singletons.items()):
    members = all_members(cls)
    hits = []
    for m, tree in trees.items():
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.value, ast.Name)
                and node.value.id == name
                and node.attr not in members
            ):
                hits.append((m, node.lineno, node.attr))
    if hits:
        print(f"--- {name} ({cls}) ---")
        for m, line, attr in sorted(set(hits), key=lambda x: (x[2], x[0], x[1])):
            flag = "REACHABLE" if m in reachable else "dead"
            print(f"  {name}.{attr:<22} {m}:{line}  [{flag}]")
print()


# --------------------------------------------------------------------------
# callback_data wiring
# --------------------------------------------------------------------------
emitted: dict[str, list[str]] = {}
for m, tree in trees.items():
    src = files[m].read_text(encoding="utf-8")
    for mm in re.finditer(r'callback_data\s*=\s*f?"([^"]+)"', src):
        raw = mm.group(1)
        prefix = raw.split("{")[0]
        emitted.setdefault(prefix, []).append(m)
    for mm in re.finditer(r'callback_data\s*=\s*([A-Z_]+)', src):
        emitted.setdefault(mm.group(1), []).append(m)

print("=== callback_data prefixes emitted, and where ===")
for k in sorted(emitted):
    where = sorted(set(emitted[k]))
    reach = any(w in reachable for w in where)
    print(f"  {k!r:<28} {', '.join(where)}  [{'reachable' if reach else 'dead'}]")
print()

print("=== registered callback prefixes (panel_manager.register / dp.callback_query) ===")
for m, tree in trees.items():
    src = files[m].read_text(encoding="utf-8")
    for mm in re.finditer(r'panel_manager\.register\(\s*f?"([^"]+)"', src):
        print(f"  {mm.group(1)!r:<28} {m}  [{'reachable' if m in reachable else 'dead'}]")
    for mm in re.finditer(r'F\.data\.startswith\(\s*"([^"]+)"', src):
        print(f"  {mm.group(1)!r:<28} {m}  [{'reachable' if m in reachable else 'dead'}]")
