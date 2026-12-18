"""Narrow public repair evidence and screen changes that mask it."""

import ast
from pathlib import PurePosixPath
import re
import textwrap

from contracts.patch import parse_patch_paths
from contracts.public_cases import exception_trace, progress, residual


def consumer_review(result, target, allowed, *, caller_hint=False):
    """Find a missing attribute at a confirmed public call site, alongside assertions."""
    failures = result.get("failure_cases", ())
    if len(failures) < 2:
        return None
    trace = exception_trace(result, target, mixed=True)
    if not trace or trace["kind"] != "AttributeError":
        return None
    frame = trace["frames"][-1]
    if not allowed(frame["path"]):
        return None
    types = []
    for case in failures:
        detail = case["diagnostic"]
        if detail.get("warnings"):
            return None
        if case["name"] == trace["case"]:
            missing = re.fullmatch(r"AttributeError: '([\w.]+)' object has no attribute '([A-Za-z_]\w*)'",
                                   detail["exception"])
            if not missing:
                return None
        else:
            if not re.search(r"\b(?:assert|AssertionError)[: ]", detail.get("body") or ""):
                return None
            # Only literal constructor names from the public assertion, never arbitrary regex.
            types.extend(re.findall(r"\b([A-Z]\w{0,47})\(", case.get("message", "")))
    review = dict(case=trace["case"], receiver=missing[1], attribute=missing[2],
                  frame=frame, types=list(dict.fromkeys(types))[:4], read_ok=False)
    if caller_hint:
        # Only the immediate caller on this exact public stack. A recursive
        # chain provides no unique upstream location.
        callers = trace["frames"][:-1]
        same = [f for f in callers if (f["path"], f["function"]) == (frame["path"], frame["function"])]
        if (len(same) == 1 and same[0] == callers[-1] and same[0]["line"] != frame["line"]
                and same[0]["line"] > 0):
            review["caller"] = same[0]
    return review


def unresolved_rule(review, lines, *, unique=False):
    """Find a concrete None return near both observed same-type overloads.

    The other overload is a clue, not proof of dispatch or class hierarchy.
    """
    rows = {r["line"]: r["text"] for r in lines}
    definitions = {}
    for number, text in rows.items():
        sig = re.fullmatch(r"@dispatch\(\s*(\w+)\s*,\s*\1\s*\)\s*(?:#.*)?", text.strip())
        func = re.match(r"def\s+(\w+)\([^()]*\):\s*(?:#.*)?$", rows.get(number+1, "").strip())
        if sig and func:
            definitions.setdefault(func[1], []).append((sig[1], number+2))
    matches = []
    for name, rules in definitions.items():
        types = [t for t, _ in rules]
        if not set(review["types"]).issubset(types) or (unique and len(set(types)) != len(types)):
            continue
        for typ, line in rules:
            if typ not in review["types"] and re.fullmatch(r"[ \t]+return None\s*(?:#.*)?", rows.get(line, "")):
                matches.append(dict(handler=name, line=line, operand=typ))
    return matches[0] if len(matches) == 1 else None


def changed_receiver(review, partial, trace, failures):
    """The caller already established equal targets, timeouts and case sets."""
    if (not review or not review.get("unresolved") or not partial or not trace or not failures
            or trace["kind"] != "AttributeError" or trace["cases"] != failures["cases"]
            or partial["remaining"] != [review["case"]] or trace["case"] != review["case"]
            or not trace["frames"] or trace["frames"][-1] != review["frame"]):
        return None
    error = failures["failures"][review["case"]]
    match = re.fullmatch(r"AttributeError: '([\w.]+)' object has no attribute '(\w+)'", error)
    if match and match[2] == review["attribute"] and match[1] != review["receiver"]:
        return match[1]
    return None


def current_dispatch(review, sources, allowed):
    """Revalidate both ends against per-file source memory, independent of prompt eviction."""
    if not review or not review.get("unresolved") or not review.get("read_ok"):
        return None
    site, pair = review["frame"], review["pair"]["path"]
    if not allowed(site["path"]) or not allowed(pair):
        return None
    statement = sources.get(site["path"], {}).get(site["line"], "").strip()
    if not statement or statement != review["statement"]:
        return None
    rows = sources.get(pair, {})
    rule = unresolved_rule(review, [dict(line=n, text=t) for n, t in rows.items()], unique=True)
    if not rule or any(rule[k] != review["unresolved"][k] for k in ("handler", "operand")):
        return None
    return rule


def _edit_fragments(action, path, lines):
    """Only inspect visible edits. Never reconstruct missing source from an older revision."""
    args = action.args
    if action.tool == "apply_patch":
        patch = args.get("patch", "")
        try:
            if parse_patch_paths(patch) != [path]:
                return None
        except ValueError:
            return None
        before, after = [], []
        in_hunk = False
        for line in patch.splitlines():
            if line.startswith("@@ "):
                in_hunk = True
                before.append("")
                after.append("")
            elif in_hunk:
                # Keep context as a separator so unrelated hunks cannot form a definition.
                if line.startswith(("-", " ")):
                    before.append(line[1:])
                if line.startswith(("+", " ")):
                    after.append(line[1:])
        return "\n".join(before), "\n".join(after)
    if args.get("path") != path:
        return None
    if action.tool == "replace_text":
        return args["old"], args["new"]
    if action.tool == "edit_lines":
        start, end = args["start"], args["end"]
        if not 1 <= start <= end or end-start >= len(lines):
            return None
        indices = range(start, end+1)
        if all(n in lines for n in indices):
            return "\n".join(lines[n] for n in indices), args["new"]
    return None


def _function_nodes(func):
    pending = list(func.body)
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield node
        pending.extend(ast.iter_child_nodes(node))


def _return_kinds(nodes):
    for node in nodes:
        if isinstance(node, ast.Return):
            value = node.value
            if value is None or (isinstance(value, ast.Constant) and value.value is None):
                yield "None"
            elif isinstance(value, ast.Constant) and type(value.value) is bool:
                yield str(value.value)
            elif isinstance(value, ast.Compare) and any(isinstance(op, (ast.Eq, ast.NotEq)) for op in value.ops):
                yield "comparison"
            else:
                yield "expression"


def _type_guard(node):
    if not isinstance(node, ast.If):
        return False
    for expr in ast.walk(node.test):
        if (isinstance(expr, ast.Call) and isinstance(expr.func, ast.Name)
                and expr.func.id == "isinstance" and len(expr.args) == 2):
            return True
        if isinstance(expr, ast.Compare) and any(
                isinstance(item, ast.Call) and isinstance(item.func, ast.Name) and item.func.id == "type"
                for item in (expr.left, *expr.comparators)):
            return True
    return False


def _forwarded_helper(func):
    """Recognize return helper(x,y) and return table[helper(y,x)] only."""
    args = func.args
    names = [a.arg for a in args.posonlyargs + args.args]
    if (len(names) != 2 or args.vararg or args.kwarg or args.kwonlyargs
            or len(func.body) != 1 or not isinstance(func.body[0], ast.Return)):
        return None
    value = func.body[0].value
    if isinstance(value, ast.Subscript) and isinstance(value.value, ast.Name):
        value = value.slice
    if (isinstance(value, ast.Call) and isinstance(value.func, ast.Name)
            and value.func.id not in names and len(value.args) == 2 and not value.keywords
            and all(isinstance(a, ast.Name) for a in value.args)
            and {a.id for a in value.args} == set(names)):
        return value.func.id
    return None


def _guarded_helper(old, new, name):
    """One local definition, no guesses about imports, wrappers or deeper calls."""
    if not name or len(new) > 40000 or re.search(r"\bdef\s+" + re.escape(name) + r"\b", old):
        return None
    try:
        tree = ast.parse(new)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return None
    bindings = [node for node in ast.walk(tree) if
                (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == name)
                or (isinstance(node, ast.Name) and node.id == name and not isinstance(node.ctx, ast.Load))
                or (isinstance(node, ast.alias) and (node.name == "*" or (node.asname or node.name) == name))]
    if len(bindings) != 1 or not isinstance(bindings[0], ast.FunctionDef) or bindings[0] not in tree.body:
        return None
    func = bindings[0]
    if (func.decorator_list or len(func.args.args + func.args.posonlyargs) != 2
            or func.args.kwonlyargs or func.args.kwarg or func.args.vararg):
        return None
    params = {a.arg for a in func.args.posonlyargs + func.args.args}
    nodes = list(_function_nodes(func))
    kinds = set(_return_kinds(nodes))
    if not kinds - {"None"} or any(isinstance(n, (ast.Yield, ast.YieldFrom)) for n in nodes):
        return None
    for node in nodes:
        if (_type_guard(node) and "None" in _return_kinds(node.body + node.orelse)
                and any(isinstance(n, ast.Name) and n.id in params for n in ast.walk(node.test))):
            return dict(name=name, observed_returns=sorted(kinds))
    return None


def mixed_dispatch_check(action, review, rule, sources, *, follow_helpers=False):
    """Audit new mixed overloads only. None can be a legitimate result, never reject on it."""
    path = review["pair"]["path"]
    fragments = _edit_fragments(action, path, sources[path])
    if not fragments:
        return None
    old, new = fragments
    # A replacement may end mid-module. Parse only the complete decorated definitions.
    header = re.compile(r"(?m)^@dispatch\([ \t]*(\w+)[ \t]*,[ \t]*(\w+)[ \t]*\)[ \t]*(?:#.*)?\n"
                        r"def[ \t]+" + re.escape(rule["handler"]) + r"[ \t]*\(")
    prior = set(header.findall(old.replace("\r\n", "\n")))
    new = new.replace("\r\n", "\n")
    added, returns = set(), set()
    type_guard = False
    helpers = set()
    for match in header.finditer(new):
        types = match.groups()
        if types in prior or set(types) != set(review["types"]):
            continue
        if types in added:
            return None
        added.add(types)
        end = re.compile(r"(?m)^\S").search(new, match.end())
        block = new[match.start():end.start() if end else len(new)]
        try:
            func = ast.parse(block).body[0]
        except (SyntaxError, ValueError, RecursionError, OverflowError):
            return None
        nodes = list(_function_nodes(func))
        if follow_helpers:
            helpers.add(_forwarded_helper(func))
        kinds = set(_return_kinds(nodes))
        returns.update(kinds)
        guarded_exit = any(_type_guard(node) and any(isinstance(s, ast.Return) for s in node.body + node.orelse)
                           for node in nodes)
        if guarded_exit and kinds & {"comparison", "True", "False"}:
            type_guard = True
    if added:
        check = dict(path=path, handler=rule["handler"], overloads=len(added),
                     observed_returns=sorted(returns), type_guard=type_guard, fallback_coverage="unverified")
        if len(helpers) == 1 and (action.tool != "apply_patch"
                                  or sum(s.startswith("@@ ") for s in action.args["patch"].splitlines()) == 1):
            helper = _guarded_helper(old, new, helpers.pop())
            if helper:
                check["helper"] = helper
        return check
    return None


def _read_block(lines, start):
    """Parse a visible suite up to its first dedent, without inventing missing lines."""
    indent = len(lines[start]) - len(lines[start].lstrip())
    end = start + 1
    while end < len(lines):
        line = lines[end]
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        end += 1
    block = ast.parse(textwrap.dedent("\n".join(lines[start:end])))
    ast.increment_lineno(block, start)
    return block.body, end


def _return_pair(body, name, offset):
    """Two unambiguous exits on the same input, with different interface needs."""
    if not body or not isinstance(body[-1], ast.Return):
        return None
    nodes = list(ast.walk(ast.Module(body=body, type_ignores=[])))
    if any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda,
                          ast.For, ast.While, ast.Try, ast.With, ast.Match, ast.comprehension))
           or (isinstance(n, ast.Name) and n.id == name and not isinstance(n.ctx, ast.Load))
           for n in nodes):
        return None
    early = [s.body[-1] for s in body if isinstance(s, ast.If) and not s.orelse
             and isinstance(s.body[-1], ast.Return)]
    if len(early) != 1 or sum(isinstance(n, ast.Return) for n in nodes) != 2:
        return None
    exits = []
    for stmt in (early[0], body[-1]):
        uses = set()
        for node in ast.walk(stmt):
            if (isinstance(node, (ast.Attribute, ast.Subscript))
                    and isinstance(node.value, ast.Name) and node.value.id == name):
                uses.add("[]" if isinstance(node, ast.Subscript) else "." + node.attr)
        if not uses:
            return None
        exits.append(dict(line=offset + stmt.lineno, interfaces=sorted(uses)[:3]))
    if exits[0]["interfaces"] != exits[1]["interfaces"]:
        return dict(receiver=name, exits=exits)
    return None


def _restores_input(lines, start, name, alias):
    """Also recognize 'saved = data; data = convert(data); if keep: data = saved'."""
    if start < 2:
        return False
    prior = ast.parse(textwrap.dedent("\n".join(lines[start-2:start]))).body
    if len(prior) != 2 or not all(isinstance(s, ast.Assign) and len(s.targets) == 1
                                  and isinstance(s.targets[0], ast.Name) for s in prior):
        return False
    save, convert = prior
    return (save.targets[0].id == alias and isinstance(save.value, ast.Name) and save.value.id == name
            and convert.targets[0].id == name and isinstance(convert.value, ast.Call)
            and any(isinstance(arg, ast.Name) and arg.id == name for arg in convert.value.args))


def _switched_returns(lines, start, offset):
    body, end = _read_block(lines, start)
    switch = body[0]
    if (not isinstance(switch, ast.If) or switch.orelse or len(switch.body) != 1
            or not isinstance(switch.body[0], ast.Assign)):
        return None
    assign = switch.body[0]
    if (len(assign.targets) != 1 or not isinstance(assign.targets[0], ast.Name)
            or not isinstance(assign.value, ast.Name) or assign.targets[0].id == assign.value.id):
        return None
    name = assign.targets[0].id
    guarded = any(isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                  and c.func.id in {"hasattr", "isinstance"} and len(c.args) == 2
                  and isinstance(c.args[0], ast.Name) and c.args[0].id == assign.value.id
                  for c in ast.walk(switch.test))
    if not guarded and not _restores_input(lines, start, name, assign.value.id):
        return None
    if len(body) != 2 or not isinstance(body[1], ast.Return):
        return _return_pair(body[1:], name, offset)
    # Only follow an immediately adjacent method with a direct positional handoff.
    call = body[1].value
    if (end == len(lines) or not isinstance(call, ast.Call) or call.keywords or len(call.args) != 1
            or not isinstance(call.args[0], ast.Name) or call.args[0].id != name
            or not isinstance(call.func, ast.Attribute) or not isinstance(call.func.value, ast.Name)
            or not lines[end].lstrip().startswith("def ")):
        return None
    stop = next((i for i in range(end + 1, len(lines))
                 if lines[i].strip() and len(lines[i])-len(lines[i].lstrip()) <=
                 len(lines[end])-len(lines[end].lstrip())), len(lines))
    helper, _ = _read_block(lines[:stop], end)
    func = helper[0]
    if not isinstance(func, ast.FunctionDef) or func.name != call.func.attr:
        return None
    args = func.args.posonlyargs + func.args.args
    if len(args) == 2 and args[0].arg == call.func.value.id:
        return _return_pair(func.body, args[1].arg, offset)
    return None


def return_branches(repair, rows):
    """Use just this repair read. Fail closed on gaps, ambiguous exits or partial syntax."""
    evidence = repair.get("evidence") or {}
    if (not repair.get("execution_confirmed") or evidence.get("kind") != "exception"
            or not re.match(r"(?:\w*IndexError|AttributeError|TypeError|KeyError):", evidence.get("payload") or "")
            or not rows or len(rows) > 200):
        return None
    offset = rows[0]["line"] - 1
    lines = [r["text"] for r in rows]
    if any(r["line"] != offset+i or "\n" in r["text"] for i, r in enumerate(rows, 1)):
        return None
    matches = []
    for i, line in enumerate(lines):
        if not re.match(r"\s*if\b", line):
            continue
        try:
            pair = _switched_returns(lines, i, offset)
        except (SyntaxError, ValueError, RecursionError, OverflowError):
            continue
        if pair:
            matches.append(pair)
    return matches[0] if len(matches) == 1 else None


def dispatch_lead(result, known, allowed):
    """A path is a reason to inspect one file, never proof of a registration."""
    choices = {}
    for key in ("matches", "definitions", "files"):
        for hit in result.get(key, ()):
            row = hit if isinstance(hit, dict) else {"path": hit}
            path, text = row.get("path"), row.get("text", "")
            if not isinstance(path, str) or not re.fullmatch(r"(?:[\w-]+/)+[\w-]+\.py", path):
                continue
            file = PurePosixPath(path)
            marker = re.search(r"@dispatch\s*\(|\bimport\s+dispatch\b", text)
            if (file.name == "__init__.py" or not marker and file.parent.name not in
                    {"handlers", "dispatch", "dispatchers", "rules", "overloads"}):
                continue
            if not allowed(path):
                continue
            line = row.get("line")
            anchor = line if marker and type(line) is int and 0 < line < 1_000_000 else 1
            start = max(1, anchor - 15)
            if anchor in known.get(path, {}):
                continue
            score = 2 if marker else int(bool(text))
            if path not in choices or score > choices[path][0]:
                choices[path] = (score, start)
    if choices:
        best = max(score for score, _ in choices.values())
        hits = [(path, start) for path, (score, start) in choices.items() if score == best]
        if len(hits) == 1:
            path, start = hits[0]
            return dict(path=path, start=start, end=start+60)
    return None


def dispatch_query(review, path, lines):
    """Look for sibling binary rules only after observing actual dispatch syntax."""
    parent = PurePosixPath(path).parent
    if (len(review["types"]) < 2 or str(parent) == "." or parent.is_absolute() or ".." in parent.parts
            or not any(row["text"].lstrip().startswith("@dispatch(") for row in lines)):
        return None
    names = "(?:" + "|".join(map(re.escape, review["types"])) + ")"
    return dict(path=str(parent), pattern=rf"^\s*@dispatch\(\s*{names}\s*,\s*{names}\s*\)", limit=24)


def paired_rules(review, result, allowed):
    """Find a unique local pair of same-type overloads worth reading together."""
    if len(review["types"]) != 2 or result.get("truncated") or result.get("binary_files_skipped"):
        return None
    files = {}
    parent = PurePosixPath(review["query"]["path"])
    for row in result.get("matches", ()):
        path, line = row["path"], row["line"]
        if PurePosixPath(path).parent != parent or not allowed(path) or type(line) is not int or line < 1:
            continue
        pair = re.match(r"\s*@dispatch\(\s*(\w+)\s*,\s*(\w+)\s*\)", row.get("text", ""))
        if pair:
            files.setdefault(path, []).append((pair.groups(), line))
    candidates = []
    for path, rows in files.items():
        if len(rows) != 2 or {pair for pair, _ in rows} != {(t, t) for t in review["types"]}:
            continue
        first, last = sorted(line for _, line in rows)
        if 0 < last-first <= 30:
            candidates.append(dict(path=path, start=max(1, first-10), end=last+20))
    return candidates[0] if len(candidates) == 1 else None


def adds_missing_method(action, review):
    """Challenge new cross-file protocol methods, not edits to an existing method."""
    args = action.args
    pattern = re.compile(r"(?m)^[ \t]*(?:async +)?def +" + re.escape(review["attribute"]) + r"\s*\(")
    consumer = review["frame"]["path"]
    if action.tool == "apply_patch":
        path = None
        for line in args.get("patch", "").splitlines():
            if line.startswith("+++ "):
                path = line[4:].partition("\t")[0].removeprefix("b/")
            elif path and path != consumer and line.startswith("+") and pattern.match(line[1:]):
                return True
        return False
    return bool(action.tool in {"replace_text", "edit_lines", "create_file"}
                and args.get("path") != consumer and not pattern.search(args.get("old", ""))
                and pattern.search(args.get("new", args.get("content", ""))))


def frame_read(action, frame):
    """An extra file is eligible only inside an explicit bounded frame window."""
    if not frame or action.tool != "read_lines":
        return False
    args = action.args
    start, end = args.get("start"), args.get("end")
    return (args.get("path") == frame["path"] and type(start) is int and type(end) is int
            and 1 <= start <= frame["line"] <= end and end-start <= 60
            and max(frame["line"]-start, end-frame["line"]) <= 40)


def repeated_residual(before, after):
    if not before or not after or before["cases"] != after["cases"]:
        return False
    return before["passed"] > 0 and before == after


def masking_edit(action):
    """Detect startup hooks and broad warning suppression in a diagnostic repair."""
    args = action.args
    paths = [args.get("path")]
    text = args.get("new", args.get("content", ""))
    if action.tool == "apply_patch":
        patch = args.get("patch")
        if not isinstance(patch, str):
            return None
        try:
            paths = parse_patch_paths(patch)
        except ValueError:
            return None  # The handler rejects malformed patches.
        text = "\n".join(line[1:] for line in patch.splitlines() if line.startswith("+"))
    for path in paths:
        if isinstance(path, str) and PurePosixPath(path.replace("\\", "/")).name.lower() in {
                "sitecustomize.py", "usercustomize.py"}:
            return "startup_hook"
    if isinstance(text, str) and re.search(
            r"\b(?:logging\.disable|(?:warnings\.)?(?:simplefilter|filterwarnings)\s*\(\s*['\"]ignore"
            r"|[\w.]*Handler\.emit\s*=(?!=)|(?:logger|logging)\.addFilter\s*\()", text):
        return "warning_filter"
    return None
