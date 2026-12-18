"""Revision-local evidence for public counterexamples. No filesystem access."""

import ast
import re
from dataclasses import dataclass, field

from contracts.patch import parse_patch_paths
from .consumer import _parse


def failed_files(action, sources, allowed):
    """Only take path hints from a rejected diff, never source text or line numbers."""
    try:
        paths = parse_patch_paths(action.args.get("patch", ""))
    except ValueError:
        return []
    if not 2 <= len(paths) <= 6 or not all(sources.get(p) and allowed(p) for p in paths):
        return []
    return paths


def signature_hint(action):
    """Show the submitted and previous signatures as fragments, not verified line anchors."""
    if action.tool not in {"edit_lines", "replace_text"}:
        return ""
    def definitions(key):
        return [s for s in action.args.get(key, "").splitlines()
                if len(s) <= 180 and re.match(r"^\s*(?:async\s+)?def\s+\w+\(", s)]
    previous, submitted = definitions("old"), definitions("new")
    if not submitted:
        return ""
    return f"本次提交中的定义（数据）{submitted[:6]}。替换前片段中的定义（数据）{previous[:4]}。"


def _hunk(action, path):
    """One exact unified hunk in this file, allowing other files in the patch."""
    patch = action.args.get("patch", "")
    try:
        if action.tool != "apply_patch" or parse_patch_paths(patch).count(path) != 1:
            return None
    except ValueError:
        return None
    rows = patch.splitlines()
    offsets = [i+2 for i, t in enumerate(rows[:-1])
               if t == "--- a/"+path and rows[i+1] == "+++ b/"+path]
    if len(offsets) != 1 or offsets[0] >= len(rows):
        return None
    i = offsets[0]
    header = re.fullmatch(r"@@ -(\d{1,6}),(\d{1,6}) \+(\d{1,6}),(\d{1,6}) @@.*", rows[i])
    if not header:
        return None
    start, size, offset, count = map(int, header.groups())
    old, new = [], []
    for line in rows[i+1:]:
        if line.startswith(("diff --git ", "--- a/")):
            break
        if not line or line[0] not in " +-":
            return None
        if line[0] != "+":
            old.append(line[1:])
        if line[0] != "-":
            new.append(line[1:])
    if len(old) == size and len(new) == count and offset == start + (size == 0):
        return offset, old, new
    return None


def _usable(line):
    return len(line) < 500 and "\r" not in line and "\n" not in line


def _accepted_rows(action, path, observed, bounds):
    """Keep only lines outside the reviewed edit or from an exactly anchored patch."""
    first, end, delta = (bounds.get(k) for k in ("start", "end", "delta"))
    if (bounds.get("truncated", True) or not all(type(i) is int for i in (first, end, delta))
            or first < 1 or end < first-1 or end+delta < first-1):
        return {}
    kept = {i if i < first else i+delta: row for i, row in observed.items()
            if (i < first or i > end) and _usable(row)}
    hunk = _hunk(action, path)
    if not hunk:
        return kept
    at, old, new = hunk
    if (len(new)-len(old) != delta or not at <= first <= at+len(old)
            or end >= at+len(old) or not all(observed.get(at+i) == row and _usable(row)
                                             for i, row in enumerate(old))):
        return kept
    # A patch can apply with an offset. Check both edges of the changed interval.
    common = 0
    while common < min(len(old), len(new)) and old[common] == new[common]:
        common += 1
    tail = 0
    while tail < min(len(old), len(new))-common and old[-1-tail] == new[-1-tail]:
        tail += 1
    if (at+common, at+len(old)-tail-1) == (first, end):
        kept.update((at+i, row) for i, row in enumerate(new) if _usable(row))
    return kept


def _registrations(text):
    tree = _parse(text)
    if tree is None:
        return set()
    aliases = {}
    signatures = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            aliases.update({a.asname: a.name for a in node.names if a.asname})
        if isinstance(node, ast.FunctionDef):
            for d in node.decorator_list:
                if (isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == "dispatch"
                        and not d.keywords and len(d.args) == 2 and all(isinstance(t, ast.Name) for t in d.args)):
                    signatures.add((node.name, *(aliases.get(t.id, t.id) for t in d.args)))
    return signatures


@dataclass
class EditContext:
    """A small second view limited to the already identified dispatch and consumer files."""

    rows: dict = field(default_factory=dict)
    inserted: dict = field(default_factory=dict)
    locations: dict = field(default_factory=dict)
    shown: dict = field(default_factory=dict)
    challenged: bool = False

    def update(self, action, changes, reviews, review, sources, allowed):
        sites = {s["path"] for s in (review.get("pair"), review.get("caller"), review.get("frame")) if s}
        for path in changes:
            previous = self.rows.pop(path, {})
            self.inserted.pop(path, None)
            if path not in sites or not allowed(path):
                continue
            bounds = reviews.get(path, {})
            rows = _accepted_rows(action, path, {**previous, **sources.get(path, {})}, bounds)
            for role in ("caller", "frame"):
                site = review.get(role)
                if site and site["path"] == path:
                    line = self.locations.get(role, site["line"])
                    if not rows or line is None:
                        line = None
                    elif line > bounds["end"]:
                        line += bounds["delta"]
                    elif line >= bounds["start"] and (bounds["delta"] or bounds["start"] != bounds["end"]):
                        line = None
                    self.locations[role] = line
            if not rows:
                continue
            self.rows[path] = rows
            lo, hi = bounds["start"], bounds["end"] + bounds["delta"]
            if hi-lo < 120 and all(n in rows for n in range(lo, hi+1)):
                self.inserted[path] = "\n".join(rows[n] for n in range(lo, hi+1))
            elif action.tool in {"replace_text", "edit_lines"} and action.args.get("path") == path:
                # Evidence of an accepted edit, not line-addressable source.
                self.inserted[path] = action.args.get("new", "")[:3000]

    def repeated_dispatch(self, action, path):
        hunk = _hunk(action, path)
        if not hunk or hunk[1] or not self.inserted.get(path):
            return False
        return bool(_registrations(self.inserted[path]) & _registrations("\n".join(hunk[2])))

    def other_risk(self, review, changes):
        pair = review["pair"]["path"]
        caller = review["caller"]["path"]
        if pair in changes and caller not in changes and "hasattr(" in self.inserted.get(caller, ""):
            return caller
        if caller in changes and pair not in changes and re.search(
                r"(?m)^\s*return .+ (?:==|!=) .+", self.inserted.get(pair, "")):
            return pair
        return None

    def guidance(self, review, allowed, step):
        snippets, audit = [], {}
        for role, left, right in (("caller", 5, 9), ("frame", 2, 14), ("pair", 0, 0)):
            site = review.get(role)
            if not site or not allowed(site["path"]):
                continue
            path = site["path"]
            rows = self.rows.get(path, {})
            if role == "pair":
                new = self.inserted.get(path, "")
                if not new.strip():
                    continue
                snippets.append(f"{path} 最近写入片段（数据）\n{new[:2000]}\n")
                audit["pair"] = path
                if re.search(r"(?m)^\s*return .+ (?:==|!=) .+", new):
                    snippets.append("结构比较会把不同写法提前判为不等。分别检验未知量代入后能相等和不能相等的两个输入。")
            else:
                at = self.locations.get(role, site["line"])
                if at not in rows or (role == "caller" and "super(" not in rows[at]):
                    continue
                body = "\n".join(f"{n}|{rows[n]}" for n in range(at-left, at+right+1) if n in rows)
                snippets.append(f"{path} 已核对的当前行（数据）\n{body[:940]}\n")
                audit[role] = path
                if role == "frame" and "hasattr(" in rows[at]:
                    snippets.append("仅判断属性存在仍会继续后续运算。检查上层调用父类前能否按输入类型分流，"
                                    "保留未决结果，避免内外两层对非数值再做算术。")
        if audit:
            self.shown[step] = audit
        return "".join(snippets)


def failure_brief(result, allowed):
    """Retain a bounded diagnostic even when stdout or the list of failures is clipped."""
    hints = []
    extra = result.get("first_exception") or {}
    error, case_id = extra.get("exception", ""), extra.get("name", "")
    if (re.fullmatch(r"[\w.\[\]/:-]{1,180}", case_id)
            and re.fullmatch(r"\w+(?:Error|Exception): [^\r\n]{1,500}", error)):
        hints.append(f"{case_id} {error[:260]}")
    for case in (result.get("failure_cases") or [])[:3]:
        diagnostic = case.get("diagnostic") or {}
        text = diagnostic.get("exception") or diagnostic.get("body") or case.get("message", "")
        text = " ".join(text.split())[:260]
        if text and text not in hints:
            hints.append(text)
    frames = []
    for path, number, method in re.findall(
            r"(?m)^([a-zA-Z0-9_./\\-]+\.py):(\d{1,6}): in (\w{1,70})\s*$", result.get("stdout", "")[:24000]):
        path = path.replace("\\", "/")
        if path.startswith("/") or ".." in path.split("/") or not allowed(path):
            continue
        frame = f"{path}:{number} {method}"
        if frame not in frames:
            frames.append(frame)
    return " | ".join(hints + (frames[:2] + frames[-3:] if len(frames) > 5 else frames))
