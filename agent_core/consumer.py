"""Bounded checks on a confirmed public failure and already visible Python snippets."""

import ast
import re
import textwrap

from .repair import current_dispatch, _edit_fragments


def _parse(text):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return None


def _function(rows, frame):
    """Parse a contiguous prefix of the observed function, never fill in missing code."""
    at = frame["line"]
    for start in range(at, max(0, at-32), -1):
        line = rows.get(start)
        if line is None or len(line) >= 500:
            return None
        if re.match(r"\s*def\s+" + re.escape(frame["function"]) + r"\s*\(", line):
            break
    else:
        return None
    indent = len(line)-len(line.lstrip())
    block = [line]
    for n in range(start+1, at+33):
        line = rows.get(n)
        if line is None or len(line) >= 500 or (line.strip() and len(line)-len(line.lstrip()) <= indent):
            break
        block.append(line)
    # A read may end inside the next compound statement.
    while len(block) > at-start:
        tree = _parse(textwrap.dedent("\n".join(block)))
        if tree and len(tree.body) == 1 and isinstance(tree.body[0], ast.FunctionDef):
            ast.increment_lineno(tree, start-1)
            return tree.body[0]
        block.pop()
    return None


def _caller_use(rows, caller, operation):
    """Confirm a complete use after super(), even if the caller's final try block is clipped."""
    func = _function(rows, caller)
    if not func:
        return None
    result = None
    for stmt in func.body:
        if (stmt.lineno == caller["line"] and isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name) and isinstance(stmt.value, ast.Call)):
            method = stmt.value.func
            if (isinstance(method, ast.Attribute) and method.attr == func.name
                    and isinstance(method.value, ast.Call) and isinstance(method.value.func, ast.Name)
                    and method.value.func.id == "super"):
                result = stmt.targets[0].id
    if not result:
        return None
    header = rows[func.lineno]
    indent = len(header) - len(header.lstrip())
    for number in range(caller["line"]+1, caller["line"]+17):
        line = rows.get(number)
        if line is None or len(line) >= 500 or (line.strip() and len(line)-len(line.lstrip()) <= indent):
            return None
        if re.match(r"\s*(?:class |(?:async )?def |" + re.escape(result) + r"\s*=(?!=))", line):
            return None
        if not re.search(r"\b" + re.escape(operation) + r"\s*\(", line):
            continue
        fragment = line.strip()
        for end in range(number, number+4):
            if end > number:
                if end not in rows or len(rows[end]) >= 500:
                    return None
                fragment += "\n" + rows[end]
            parsed = _parse(fragment)
            if parsed:
                break
        if not parsed or len(parsed.body) != 1:
            return None
        stmt = parsed.body[0]
        if not isinstance(stmt, (ast.Assign, ast.Return, ast.Expr)):
            return None
        call = stmt.value
        if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                and call.func.id == operation and call.args):
            arg = call.args[0]
            if isinstance(arg, ast.Call) and isinstance(arg.func, ast.Attribute):
                arg = arg.func.value
            if isinstance(arg, ast.Name) and arg.id == result:
                return dict(result=result, caller_use=number)
        return None
    return None


def _consumers(func, site, attribute):
    """Require the same binary operation before the failure and at a downstream call."""
    nodes = list(ast.walk(func))
    if any(n is not func and isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef,
                                           ast.ClassDef, ast.NamedExpr)) for n in nodes):
        return None
    tests = [n for n in nodes if isinstance(n, ast.If) and n.lineno == site]
    if len(tests) != 1 or not isinstance(tests[0].test, ast.Call):
        return None
    method = tests[0].test.func
    if not (isinstance(method, ast.Attribute) and method.attr == attribute
            and isinstance(method.value, ast.Name)):
        return None
    name = method.value.id
    if any(isinstance(n, (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp))
           and any(isinstance(x, ast.Name) and x.id == name for x in ast.walk(n)) for n in nodes):
        return None
    assignments = {n.lineno: n.value for n in nodes if isinstance(n, ast.Assign)
                   and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                   and n.targets[0].id == name and isinstance(n.value, ast.BinOp)}
    before = [n for n in assignments if n < site]
    if len(before) != 1:
        return None
    origin = assignments[before[0]]
    inputs = {n.id for n in ast.walk(origin) if isinstance(n, ast.Name)}
    if not inputs or any(isinstance(n, ast.Call) for n in ast.walk(origin)):
        return None
    later = sorted((n for n in nodes if isinstance(n, ast.Call) and n.lineno > tests[0].end_lineno
                    and isinstance(n.func, ast.Name) and n.args
                    and isinstance(n.args[0], ast.Name) and n.args[0].id == name), key=lambda n: n.lineno)
    if not later:
        return None
    call = later[0]
    stores = [n for n in nodes if isinstance(n, ast.Name) and not isinstance(n.ctx, ast.Load)
              and before[0] < n.lineno <= call.lineno]
    # An operand can be normalized in place (x = x.normalized). Report the
    # repeated expression, never assert object identity or branch reachability.
    derived = set()
    for stmt in nodes:
        if not (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)):
            continue
        root = stmt.value.func if isinstance(stmt.value, ast.Call) else stmt.value
        while isinstance(root, ast.Attribute):
            root = root.value
        if isinstance(root, ast.Name) and root.id == stmt.targets[0].id:
            derived.add(stmt.targets[0])
    if any(n.id in inputs and n not in derived for n in stores):
        return None
    writes = [n.lineno for n in stores if n.id == name]
    if len(writes) != 1 or not site < writes[0] < call.lineno or writes[0] not in assignments:
        return None
    if ast.dump(assignments[writes[0]]) != ast.dump(origin):
        return None
    return dict(variable=name, computed=before[0], repeated=writes[0], downstream=call.lineno,
                operation=call.func.id)


def repeated_use(review, sources, allowed, *, require_dispatch=True):
    """Prove the inner use before spending a focused read on the direct caller."""
    if not review or not review.get("caller") or not review.get("read_ok"):
        return None
    if require_dispatch:
        if not current_dispatch(review, sources, allowed):
            return None
    else:
        site = review["frame"]
        if (review.get("pair") or not allowed(site["path"])
                or sources.get(site["path"], {}).get(site["line"], "").strip() != review.get("statement")):
            return None
    return _inner_use(review, sources)


def _inner_use(review, sources):
    caller, site = review["caller"], review["frame"]
    if (caller["path"] != site["path"] or caller["function"] != site["function"]
            or caller["line"] == site["line"]):
        return None
    rows = sources.get(site["path"], {})
    func = _function(rows, site)
    if not func:
        return None
    return _consumers(func, site["line"], review["attribute"])


def consumer_chain(review, sources, allowed):
    """Give coordinates only while both ends and the mixed-dispatch evidence are current."""
    if not review or not current_dispatch(review, sources, allowed):
        return None
    return current_caller_chain(review, sources, allowed)


def current_caller_chain(review, sources, allowed):
    """Revalidate only the consumer file after an accepted change to the dispatch file."""
    if not review or not review.get("caller_read_step") or not review.get("caller"):
        return None
    site = review["frame"]
    if (not allowed(site["path"]) or sources.get(site["path"], {}).get(site["line"], "").strip()
            != review.get("statement")):
        return None
    uses = _inner_use(review, sources)
    if not uses:
        return None
    caller, site = review["caller"], review["frame"]
    outer = _caller_use(sources[site["path"]], caller, uses["operation"])
    if outer:
        return dict(uses, path=site["path"], site=site["line"], caller=caller["line"], **outer)
    return None


def refreshed_caller(caller, result):
    """Re-anchor a shifted parent call on a fresh, contiguous, visible read."""
    if not caller or caller["path"] != result.get("path"):
        return None
    rows = {r["line"]: r["text"] for r in result.get("lines", ())}
    method = caller["function"]
    pattern = re.compile(r"\bsuper\([^()\n]*\)\s*\.\s*" + re.escape(method) + r"\s*\(")
    calls = [n for n, text in rows.items() if pattern.search(text)]
    if len(calls) != 1:
        return None
    at, = calls
    fn = _function(rows, dict(caller, line=at))
    if not fn:
        return None
    for stmt in fn.body:
        if (stmt.lineno != at or not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1
                or not isinstance(stmt.targets[0], ast.Name) or not isinstance(stmt.value, ast.Call)):
            continue
        call = stmt.value.func
        if not (isinstance(call, ast.Attribute) and call.attr == method
                and isinstance(call.value, ast.Call) and isinstance(call.value.func, ast.Name)
                and call.value.func.id == "super"):
            return None
        name = stmt.targets[0].id
        later = [n for n in fn.body if n.lineno > at]
        for node in later:
            if any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda))
                   or (isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, ast.Store))
                   for n in ast.walk(node)):
                break
            uses = [n.lineno for n in ast.walk(node) if isinstance(n, ast.Name) and n.id == name]
            if uses:
                return dict(path=caller["path"], start=fn.lineno, call=at, result=name,
                            use=min(uses), end=min(fn.end_lineno, at+24))
    return None


def local_guard(action, chain, sources):
    """Recognize only a single changed condition which preserves the original failing call."""
    path, at, name = chain["path"], chain["site"], chain["variable"]
    rows = sources[path]
    fragments = _edit_fragments(action, path, rows)
    if not fragments:
        return False
    old, new = fragments
    if action.tool == "apply_patch":
        patch = action.args["patch"].splitlines()
        hunks = [s for s in patch if s.startswith("@@ ")]
        if len(hunks) != 1 or not re.match(r"^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@", hunks[0]):
            return False
        start = int(re.match(r"^@@ -(\d+)", hunks[0])[1])
        left, right = old.splitlines()[1:], new.splitlines()[1:]
        if len(left) != len(right) or [start+i for i, (a, b) in enumerate(zip(left, right)) if a != b] != [at]:
            return False
        old, new = left[at-start], right[at-start]
    elif action.tool == "edit_lines" and (action.args["start"], action.args["end"]) != (at, at):
        return False
    if not old or "\n" in old or "\n" in new or rows[at].count(old) != 1:
        return False

    def condition(line):
        text = re.sub(r"^elif\b", "if", line.strip())
        tree = _parse(text + "\n    pass")
        if tree and len(tree.body) == 1 and isinstance(tree.body[0], ast.If):
            return tree.body[0].test

    original = condition(rows[at])
    updated = condition(rows[at].replace(old, new))
    if (not isinstance(original, ast.Call) or not isinstance(updated, ast.BoolOp)
            or not isinstance(updated.op, ast.And) or len(updated.values) != 2
            or ast.dump(updated.values[1]) != ast.dump(original)):
        return False
    guard = updated.values[0]
    return (isinstance(guard, ast.Call) and isinstance(guard.func, ast.Name)
            and guard.func.id in {"hasattr", "isinstance"} and len(guard.args) == 2
            and isinstance(guard.args[0], ast.Name) and guard.args[0].id == name)


def probe_methods(result):
    """Names only, from a complete, already read public example file."""
    lines = result.get("lines", ())
    if (result.get("truncated") or not lines or len(lines) > 200 or result.get("total_lines") != len(lines)
            or any(row["line"] != i for i, row in enumerate(lines, 1))):
        return None
    tree = _parse("\n".join(row["text"] for row in lines))
    if tree:
        return {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    return None


def uncovered_conversion(task, types, methods):
    """Read, never execute, a direct public example of the form object.method(OtherType)."""
    examples = set()
    for line in task[:16000].splitlines():
        match = re.fullmatch(r"\s*>>>\s+(\w{1,40})\.([a-zA-Z]\w{0,47})\((\w{1,48})\)\s*", line)
        if match and match[3] in types and match[2] not in methods and _parse(line.split(">>>", 1)[1].strip()):
            examples.add((match[2], match[3]))
    if len(examples) == 1:
        method, operand = examples.pop()
        return dict(method=method, operand=operand)
