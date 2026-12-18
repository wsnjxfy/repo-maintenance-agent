"""Small, revocable excerpts and conservative evidence from public observations."""

import ast
import re

from .consumer import _parse
from .context import intervals
from .revision import postimage


def excerpts(sources, allowed, window, review, index, *, limit=4200):
    """Round-robin by file. Never fill gaps from disk, stale hints or clipped lines."""
    review = review or {}
    anchors = {}

    def add(path, line, left=2, right=6):
        if line in sources.get(path, {}):
            anchors.setdefault(path, []).append((line, left, right))

    for name in ("caller", "frame"):
        hit = review.get(name) or {}
        add(hit.get("path"), hit.get("line"), 5, 10)
    if index:
        add(index["path"], index["line"], 2, 6)
    rule = review.get("unresolved")
    if rule:
        add(review["pair"]["path"], rule["line"], 3, 1)
    types = set(review.get("types", ()))
    for path, rows in sources.items():
        # Prefer observed classes of the failing operands and their public entry points.
        definitions = []
        for n, text in sorted(rows.items()):
            definition = re.match(r"\s*(class|def)\s+([A-Za-z_]\w*)", text)
            if definition:
                definitions.append((n, definition[2]))
                if definition[1] == "class" and definition[2] in types:
                    add(path, n)
            elif any(re.search(r"\b"+re.escape(t)+r"\b", text) for t in types) and "@dispatch" in text:
                add(path, n, 0, 4)
        for n, name in definitions:
            if name in ("transform", "_transform") and index and index["path"] == path:
                add(path, n, 1, 8)
            elif not name.startswith("__"):
                add(path, n, 1, 5)
    chunks, spans, selected = [], {}, {}
    remaining = limit
    for rank in range(4):
        for path, sites in list(anchors.items())[:6]:
            if len(sites) <= rank or not allowed(path):
                continue
            rows = sources[path]
            shown = window.lines.get(path, {}) if window else {}
            n, left, right = sites[rank]
            already = selected.setdefault(path, set())
            if n in shown or n in already:
                continue
            eligible = [i for i in range(n-left, n+right+1)
                        if i in rows and i not in already and i not in shown and len(rows[i]) < 500
                        and "\n" not in rows[i] and "\r" not in rows[i]]
            for a, b in intervals(eligible):
                if not a <= n <= b:
                    continue
                while a < b and sum(len(rows[i])+9 for i in range(a, b+1)) > 900:
                    if b-n >= n-a:
                        b -= 1
                    else:
                        a += 1
                text = "\n"+path+"\n"+"\n".join(f"{i}|{rows[i]}" for i in range(a,b+1))
                if len(text) <= remaining:
                    remaining -= len(text)
                    chunks.append(text)
                    spans.setdefault(path, []).append((a,b))
                    already.update(range(a,b+1))
    return "".join(chunks), spans


def adjacent_rules(rows, operands, handlers):
    """Report observed sibling overloads, never infer missing ones from a partial file."""
    if len(operands) != 2 or not handlers:
        return []
    found = []
    for line, text in sorted(rows.items()):
        match = re.fullmatch(r"@dispatch\(\s*(\w+)\s*,\s*(\w+)\s*\)\s*(?:#.*)?", text)
        if not match:
            continue
        a, b = match.groups()
        if (a in operands) == (b in operands):
            continue
        fn = re.match(r"def (\w+)\(", rows.get(line + 1, ""))
        if fn and fn[1] in handlers:
            found.append((line, a, b))
    return found[:4]


def unused_helpers(action, path, rows, total, review):
    """Check a complete observed module. Absence of a local use is advisory only."""
    if not total or total > 500 or set(rows) != set(range(1, total+1)) or any(
            len(line) >= 500 for line in rows.values()):
        return []
    before = [rows[i] for i in range(1, total+1)]
    after = postimage(action, path, before, review)
    if not after:
        return []
    old, new = (_parse("\n".join(body)) for body in (before, after))
    if not old or not new:
        return []

    def definitions(tree):
        return {f.name for f in tree.body if isinstance(f, ast.FunctionDef)
                and f.name.startswith("_") and not f.name.startswith("__") and not f.decorator_list}

    used = {n.id for n in ast.walk(new) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    return sorted(definitions(new) - definitions(old) - used)[:3]

