"""Conservative incremental checks on the two snapshots of a visible Python edit."""

import ast
import builtins
import symtable
import warnings


DECORATOR_NAME = "unbound_decorator_argument"


def _bare_names(tree, root):
    """Check runtime call targets and type arguments resolved as globals in this function."""
    module = set(dir(builtins)) | {"__file__", "__cached__", "__path__", "__all__", "__annotations__"}
    module.update(s.get_name() for s in root.get_symbols() if s.is_assigned() or s.is_imported())
    tables = {}
    stack = [root]
    while stack:
        table = stack.pop()
        stack.extend(table.get_children())
        if table.get_type() == "function":
            tables[(table.get_name(), table.get_lineno())] = table
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        table = tables.get((fn.name, fn.lineno))
        if table is None:
            continue
        missing = {s.get_name() for s in table.get_symbols()
                   if s.is_global() and s.is_referenced() and s.get_name() not in module}
        if not missing:
            continue
        nodes = list(fn.body)
        while nodes:
            node = nodes.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda,
                                 ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                continue
            nodes.extend(ast.iter_child_nodes(node))
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            candidates = [node.func]
            if node.func.id in ("isinstance", "issubclass") and len(node.args) == 2:
                arg = node.args[1]
                candidates.extend(arg.elts if isinstance(arg, ast.Tuple) else [arg])
            for name in candidates:
                if isinstance(name, ast.Name) and name.id in missing:
                    yield name.id, name.lineno


def _findings(text, decorator_names, bare_names):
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
            return None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in {
                "exec", "globals", "locals", "eval"}:
            return None
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "vars" and not node.args):
            decorator_names = False
            bare_names = False
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id not in bound:
            unresolved.setdefault(("unbound_attribute_root", node.value.id), node.lineno)
    if decorator_names:
        # Only direct module definitions. Decorator arguments in nested scopes,
        # compound expressions and * / ** unpacking need more binding context.
        for definition in tree.body:
            if not isinstance(definition, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            for call in definition.decorator_list:
                if not isinstance(call, ast.Call):
                    continue
                args = call.args + [kw.value for kw in call.keywords if kw.arg is not None]
                for arg in args:
                    if isinstance(arg, ast.Name) and arg.id not in bound:
                        unresolved.setdefault((DECORATOR_NAME, arg.id), arg.lineno)
    if bare_names:
        for name, line in _bare_names(tree, root):
            key = ("unbound_runtime_name", name)
            unresolved[key] = min(line, unresolved.get(key, line))
    return unresolved


def review(original, before, after, *, decorator_names=True, bare_names=True):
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
        prior = _findings(baseline, decorator_names, bare_names)
        # An incomplete or dynamic baseline cannot establish a new missing binding.
        check_names = decorator_names and prior is not None and not any(k == "syntax" for k, _ in prior)
        current = _findings(right, check_names, bare_names and prior is not None
                            and not any(k == "syntax" for k, _ in prior)) or {}
        findings = [dict(kind=kind, detail=detail, line=line)
                    for (kind, detail), line in current.items() if (kind, detail) not in (prior or {})]
        return dict(start=start+1, end=len(lines)-tail, delta=len(updated)-len(lines),
                    findings=findings[:4], truncated=len(findings) > 4)
    except (ValueError, RecursionError, OverflowError):
        return {"skipped": "unsupported_source"}
