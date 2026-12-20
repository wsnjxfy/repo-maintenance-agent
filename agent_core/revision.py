"""Re-check a small, fully observed dispatch module across accepted revisions."""

import ast
import re
from dataclasses import dataclass

from contracts.patch import parse_patch_paths
from .agent import Action
from .consumer import _parse
from .repair import mixed_dispatch_check


def _patch(lines, patch, path):
    """Only an unambiguous single hunk in this file. Ignore other files' bodies."""
    try:
        if parse_patch_paths(patch).count(path) != 1:
            return None
    except ValueError:
        return None
    rows = patch.splitlines()
    anchors = [i+2 for i, row in enumerate(rows[:-1])
               if row == "--- a/"+path and rows[i+1] == "+++ b/"+path]
    if len(anchors) != 1 or anchors[0] >= len(rows):
        return None
    i = anchors[0]
    h = re.fullmatch(r"@@ -(\d{1,6}),(\d{1,6}) \+(\d{1,6}),(\d{1,6}) @@.*", rows[i])
    if not h:
        return None
    at, size, offset, count = map(int, h.groups())
    if not size or not 1 <= at == offset <= len(lines):
        return None
    old, new = [], []
    for row in rows[i+1:]:
        if row.startswith(("--- a/", "diff --git ")):
            break
        if not row or row[0] not in " +-":
            return None
        if row[0] != "+":
            old.append(row[1:])
        if row[0] != "-":
            new.append(row[1:])
    if len(old) == size and len(new) == count and lines[at-1:at-1+size] == old:
        return lines[:at-1] + new + lines[at-1+size:]
    return None


def postimage(action, path, lines, review):
    """Require the same minimal changed interval as the independent edit observation."""
    args = action.args
    if review.get("truncated", True) or review.get("findings"):
        return None
    if action.tool == "apply_patch":
        after = _patch(lines, args["patch"], path)
    elif args.get("path") != path:
        return None
    elif action.tool == "replace_text":
        old = args["old"].replace("\r\n", "\n")
        text = "\n".join(lines)+"\n"
        if not old or text.count(old) != 1:
            return None
        after = text.replace(old, args["new"]).splitlines()
    elif action.tool == "edit_lines" and 1 <= args["start"] <= args["end"] <= len(lines):
        after = lines[:args["start"]-1] + args["new"].splitlines() + lines[args["end"]:]
    else:
        return None
    if not after or len(after) > 400 or sum(map(len, after)) > 39000 or after == lines:
        return None
    start = 0
    n = min(len(lines), len(after))
    while start < n and lines[start] == after[start]:
        start += 1
    tail = 0
    while tail < n-start and lines[-1-tail] == after[-1-tail]:
        tail += 1
    if (start+1, len(lines)-tail, len(after)-len(lines)) == tuple(review.get(k) for k in ("start", "end", "delta")):
        return after
    return None


def _reciprocal(func):
    """Only a direct aggregation of two reversed calls on the two parameters."""
    params = [x.arg for x in func.args.posonlyargs + func.args.args]
    if len(params) != 2 or len(func.body) != 1 or not isinstance(func.body[0], ast.Return):
        return None
    value = func.body[0].value
    if (not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name) or value.keywords
            or len(value.args) != 1 or not isinstance(value.args[0], (ast.List, ast.Tuple))):
        return None
    calls = value.args[0].elts
    if len(calls) != 2:
        return None
    pairs = set()
    for call in calls:
        if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute)
                or not isinstance(call.func.value, ast.Name) or len(call.args) != 1
                or not isinstance(call.args[0], ast.Name) or call.keywords):
            return None
        pairs.add((call.func.value.id, call.args[0].id))
    if pairs == {tuple(params), tuple(reversed(params))} and calls[0].func.attr == calls[1].func.attr:
        return calls[0].func.attr
    return None


@dataclass
class DispatchRevision:
    original: list
    current: list
    rule: dict
    chain: dict
    evidence: dict

    @classmethod
    def observe(cls, action, consumer, rule, chain, rows, total, review, step, previous=None):
        path = consumer["pair"]["path"]
        if previous:
            original, before = previous.original, previous.current
        elif (type(total) is int and 0 < total <= 300 and set(rows) == set(range(1, total+1))
              and all(len(row) < 500 for row in rows.values())):
            original = before = [rows[i] for i in range(1, total+1)]
        else:
            return None
        after = postimage(action, path, before, review)
        if not after:
            return None
        old, new = "\n".join(original), "\n".join(after)
        tree = _parse(new)
        if not tree or not _parse(old):
            return None
        change = Action("replace_text", dict(path=path, old=old, new=new))
        check = mixed_dispatch_check(change, consumer, rule, {path: {}}, follow_helpers=True)
        if not check or check["overloads"] != 2:
            return None
        matches = []
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef) or node.name != rule["handler"]:
                continue
            for dec in node.decorator_list:
                if (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name) and dec.func.id == "dispatch"
                        and len(dec.args) == 2 and all(isinstance(a, ast.Name) for a in dec.args)
                        and {a.id for a in dec.args} == set(consumer["types"])):
                    matches.append(_reciprocal(node))
        if len(matches) != 2:
            return None
        if matches[0] and matches[0] == matches[1]:
            check["reciprocal"] = matches[0]
        elif not check.get("helper"):
            return None
        check.update(step=step, first_step=previous.evidence["first_step"] if previous else step)
        return cls(original, after, rule, chain, check)
