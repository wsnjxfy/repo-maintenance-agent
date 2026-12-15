"""Narrow public repair evidence and screen changes that mask it."""

from pathlib import PurePosixPath
import re

from contracts.patch import parse_patch_paths
from contracts.public_cases import exception_trace, progress, residual


def consumer_review(result, target, allowed):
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
    return dict(case=trace["case"], receiver=missing[1], attribute=missing[2],
                frame=frame, types=list(dict.fromkeys(types))[:4], read_ok=False)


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
