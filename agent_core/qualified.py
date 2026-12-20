"""Correlate a new qualified call with prior calls and complete public diagnostics."""

import ast
from collections import defaultdict
import re

from contracts.public_cases import failed_cases


def _index(source):
    """Keep only unambiguous module-level imports, even across nested scopes."""
    tree = ast.parse(source)
    roots = {}
    blocked = set()
    calls = defaultdict(list)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                if alias.name == "*":
                    return {}, {}
                name = alias.asname or alias.name.partition(".")[0]
                if (name in roots or node not in tree.body or
                        isinstance(node, ast.ImportFrom) and node.level):
                    blocked.add(name)
                elif isinstance(node, ast.ImportFrom):
                    roots[name] = f"{node.module}.{alias.name}"
                else:
                    roots[name] = alias.name if alias.asname else name
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            blocked.add(node.id)
        elif isinstance(node, ast.arg):
            blocked.add(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler,
                               ast.MatchAs, ast.MatchStar)):
            blocked.add(node.name)
        elif isinstance(node, ast.MatchMapping):
            blocked.add(node.rest)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            func = node.func
            if isinstance(func.value, ast.Name):
                calls[func.attr].append((func.value.id, func.lineno))
    return {k: v for k, v in roots.items() if k not in blocked}, calls


def qualified_change(action, path, lines, total, change):
    """Reconstruct only bounded, fully observed files. Never read a file here."""
    args = action.args
    if (args.get("path") != path or not path.endswith(".py") or not total or total > 1000
            or len(lines) != total or change.get("truncated") or change.get("findings")
            or not all(type(change.get(key)) is int for key in ("start", "end", "delta"))
            or not all(i in lines and len(lines[i]) < 500 for i in range(1, total+1))):
        return None
    before = [lines[i] for i in range(1, total+1)]
    source = "\n".join(before) + "\n"
    if action.tool == "replace_text":
        old, new = (args[key].replace("\r\n", "\n") for key in ("old", "new"))
        if not old or source.count(old) != 1:
            return None
        after = source.replace(old, new).splitlines()
    elif action.tool == "edit_lines":
        after = before[:args["start"]-1] + args["new"].splitlines() + before[args["end"]:]
    else:
        return None
    start, end, delta = (change[key] for key in ("start", "end", "delta"))
    if (len(after) != total+delta or not 1 <= start <= end+delta <= len(after)
            or before[:start-1] != after[:start-1] or before[end:] != after[end+delta:]):
        return None
    try:
        imports, prior = _index(source)
        current, calls = _index("\n".join(after))
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return None
    candidates = []
    for attr, sites in calls.items():
        providers = {name for name, _ in prior.get(attr, ())}
        if len(providers) != 1:
            continue
        provider, = providers
        examples = [n for name, n in sites if name == provider and not start <= n <= end+delta]
        if not examples or provider not in imports or imports[provider] != current.get(provider):
            continue
        for name, line in sites:
            if (start <= line <= end+delta and name in imports and imports[name] == current.get(name)
                    and imports[name] != imports[provider]):
                candidates.append(dict(path=path, line=line, root=name, module=imports[name],
                                       attr=attr, provider=provider, example=min(examples, key=lambda n: abs(n-line))))
    return candidates[0] if len(candidates) == 1 else None


def warning_call(warning, result, checks, allowed):
    """Use the complete structured diagnostic, never a clipped message as a path."""
    cases = failed_cases(result)
    if (not warning or not warning["warnings"] or not all(warning["warnings"]) or not cases
            or result.get("truncated") or result["case_set_sha256"] != warning["cases"]
            or set(cases) != {warning["name"]}):
        return None
    detail = cases[warning["name"]]
    body = (detail.get("body") or "").replace("\\", "/")
    error = detail.get("exception") or ""
    match = re.fullmatch(r"AttributeError: module '([\w.]+)' has no attribute '(\w+)'", error)
    if (not match or detail.get("warnings") or body.count(error) != 1
            or not re.search(r"\bassert -?[1-9]\d* == 0$", body)):
        return None
    frames = re.findall(r'File "([^"]+)", line (\d+), in ', body.partition(error)[0])
    if not frames:
        return None
    file, number = frames[-1]
    found = [c for c in checks if (c["module"], c["attr"]) == match.groups()
             and ("/" + file).endswith("/" + c["path"]) and str(c["line"]) == number
             and allowed(c["path"])]
    return found[0] if len(found) == 1 else None


def confirmed_call(check, result):
    if result.get("path") != check["path"]:
        return False
    for row in result.get("lines", ()):
        if row["line"] != check["line"]:
            continue
        try:
            tree = ast.parse(row["text"].strip())
        except (SyntaxError, ValueError, RecursionError, OverflowError):
            return False
        return any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                   and isinstance(n.func.value, ast.Name) and n.func.value.id == check["root"]
                   and n.func.attr == check["attr"] for n in ast.walk(tree))
    return False
