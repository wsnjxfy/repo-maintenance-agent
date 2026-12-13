"""Deterministic views of public issue text and recent, actually displayed reads."""

from collections import defaultdict
from dataclasses import dataclass
import json
import re


# Only collapse repeated diagnostics inside shell/log output. Never summarize
# examples, tracebacks, configuration or prose by a blind head/tail cut.
_FENCE = re.compile(
    r"(?ms)^([ \t]*\x60{3}(?:shell|console|text|log|bash|sh|plaintext)?[ \t]*\r*\n)"
    r"(.*?)(^[ \t]*\x60{3}[ \t]*\r*$)", re.IGNORECASE)
_DIAGNOSTIC = re.compile(r"^(?P<path>.+?):\d+:\d+:\s*(?P<code>[A-Z]+\d+)\b")


def compact_task(text):
    """Keep first and last occurrences of each file/rule pair and their counts."""
    def shorten(match):
        header, body, footer = match.groups()
        if len(body) < 4096:
            return match.group()
        lines = body.splitlines(keepends=True)
        groups = defaultdict(list)
        for index, line in enumerate(lines):
            diagnostic = _DIAGNOSTIC.match(line)
            if diagnostic:
                groups[diagnostic.groups()].append(index)
        replacements = {}
        for indices in groups.values():
            if len(indices) >= 4:
                for index in indices[1:-1]:
                    replacements[index] = ""
                replacements[indices[1]] = f"… 同文件同诊断码省略 {len(indices)-2} 条 …\n"
        if not replacements:
            return match.group()
        result = header + "".join(replacements.get(i, line) for i, line in enumerate(lines)) + footer
        return result if len(result) < len(match.group()) else match.group()

    return _FENCE.sub(shorten, text) if len(text) >= 4096 else text


def compact_read(result, original):
    """Render only rows that survived the normal contiguous display limit."""
    rows = result.get("lines")
    if not isinstance(rows, list) or not rows:
        return original
    header = {k: v for k, v in result.items() if k != "lines"}
    lines = [json.dumps(header, ensure_ascii=False, separators=(",", ":"))]
    for row in rows:
        if (not isinstance(row, dict) or type(row.get("line")) is not int
                or not isinstance(row.get("text"), str) or "\n" in row["text"] or "\r" in row["text"]):
            return original
        lines.append(f"{row['line']}|{row['text']}")
    text = "\n".join(lines)
    return text if len(text) < len(original) else original


def compact_observation(tool, observation, original):
    """Keep the original event intact and compress its model-facing view only."""
    try:
        value = json.loads(original)
    except json.JSONDecodeError:
        return original
    result = value.get("result") if isinstance(value, dict) else None
    if not isinstance(result, dict):
        return original
    if tool == "run_visible_tests" and result.get("status") in {"passed", "failed"}:
        cases = (observation.get("result") or {}).get("failure_cases") or []
        if result.get("status") == "passed" or len(cases) == result.get("failed"):
            result.pop("stdout_tail", None)
            if cases:
                result["failures"] = [[c.get("name"), c.get("message")] for c in cases]
    if tool == "search_text" and result.get("matches"):
        matches = result["matches"]
        if all(isinstance(m, dict) and set(m) == {"path", "line", "text"} for m in matches):
            result["matches"] = [[m["path"], m["line"], m["text"]] for m in matches]
            result["fields"] = ["path", "line", "text"]
    text = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return text if len(text) < len(original) else original


def intervals(numbers):
    """Inclusive runs of line numbers. Never construct a range from model arguments."""
    spans = []
    for n in sorted(set(numbers)):
        if spans and n == spans[-1][1] + 1:
            spans[-1] = (spans[-1][0], n)
        else:
            spans.append((n, n))
    return spans


class ReadWindow:
    """A per-prompt index. Older observations may inform hints, never suppress I/O."""

    def __init__(self):
        self.lines = defaultdict(dict)
        self.ends = {}

    def add(self, result, step):
        path = result.get("path")
        if not isinstance(path, str):
            return
        if type(result.get("total_lines")) is int:
            self.ends[path] = result["total_lines"]
        for item in result.get("lines", ()):
            if isinstance(item, dict) and type(item.get("line")) is int:
                self.lines[path][item["line"]] = step

    def forget(self, paths):
        for path in paths:
            self.lines.pop(path, None)
            self.ends.pop(path, None)

    def describe(self):
        items = []
        for path, seen in list(self.lines.items())[-6:]:
            spans = ",".join(f"{a}-{b}" for a, b in intervals(seen)[:6])
            items.append(f"{path} [{spans}]")
        return "；".join(items)

    def missing(self, args):
        """Return uncovered spans and one contributing step, or None without overlap."""
        path = args["path"]
        seen = self.lines.get(path)
        if not seen:
            return None
        start = args.get("start", 1)
        end = args.get("end", self.ends.get(path))
        if end is None:
            return None
        end = min(end, self.ends.get(path, end))
        overlap = [n for n in seen if start <= n <= end]
        if not overlap:
            return None
        gaps = []
        cursor = start
        for left, right in intervals(overlap):
            if cursor < left:
                gaps.append((cursor, left-1))
            cursor = right+1
        if cursor <= end:
            gaps.append((cursor, end))
        return gaps, seen[overlap[0]]


@dataclass
class PromptView:
    task: str
    recent: str
    count: int
    window: ReadWindow | None
    recovery: bool
