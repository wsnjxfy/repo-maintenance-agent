"""Conservative incremental checks on the two snapshots of a visible Python edit."""

import ast
import builtins
import symtable
import warnings


def _findings(text):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", SyntaxWarning)
        try:
            tree = ast.parse(text)
            root = symtable.symtable(text, "<edit>", "exec")
            compile(tree, "<edit>", "exec")
        except SyntaxError as exc:
            return {("syntax", exc.msg[:160]): exc.lineno or 1}
    bound = set(dir(builtins)) | {"__file__", "__cached__", "__path__", "__all__", "__annotations__"}
    scopes = [root]
    while scopes:
        scope = scopes.pop()
        scopes.extend(scope.get_children())
        # An alternative binding in any scope makes a warning less certain.
        bound.update(s.get_name() for s in scope.get_symbols()
                     if s.is_assigned() or s.is_imported() or s.is_parameter() or s.is_free())
    unresolved = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and any(alias.name == "*" for alias in node.names):
            return {}
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {
                "exec", "globals", "locals", "eval"}:
            return {}
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id not in bound:
            unresolved.setdefault(("unbound_attribute_root", node.value.id), node.lineno)
    return unresolved


def review(original, before, after):
    """Compare with the first revision for defects and the last revision for coordinates."""
    try:
        baseline, left, right = (data.decode("utf-8-sig") for data in (original, before, after))
        lines, updated = left.splitlines(), right.splitlines()
        start = 0
        while start < min(len(lines), len(updated)) and lines[start] == updated[start]:
            start += 1
        tail = 0
        while tail < min(len(lines), len(updated)) - start and lines[-1-tail] == updated[-1-tail]:
            tail += 1
        prior = _findings(baseline)
        findings = [dict(kind=kind, detail=detail, line=line)
                    for (kind, detail), line in _findings(right).items() if (kind, detail) not in prior]
        return dict(start=start+1, end=len(lines)-tail, delta=len(updated)-len(lines),
                    findings=findings[:4], truncated=len(findings) > 4)
    except (ValueError, RecursionError, OverflowError):
        return {"skipped": "unsupported_source"}
