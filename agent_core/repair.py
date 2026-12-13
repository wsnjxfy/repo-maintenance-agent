"""Narrow public repair evidence and screen changes that mask it."""

from pathlib import PurePosixPath
import re

from contracts.patch import parse_patch_paths
from contracts.public_cases import failed_cases


def residual(result):
    cases = failed_cases(result)
    if not cases:
        return None
    return dict(cases=result["case_set_sha256"], passed=result.get("passed", 0),
                failures={name: (detail.get("exception") or detail["body"])[:500]
                          for name, detail in cases.items()})


def progress(before, after):
    """Require a strict reduction in failures without swapping the failing cases."""
    if not before or not after or before["cases"] != after["cases"]:
        return None
    prior, now = before["failures"], after["failures"]
    if not now.keys() < prior.keys() or after["passed"] - before["passed"] != len(prior)-len(now):
        return None
    # A new crash on a surviving case is not evidence that this revision is safer.
    for name in now:
        previous_error = re.match(r"\w+(?:Error|Exception):", prior[name])
        current_error = re.match(r"\w+(?:Error|Exception):", now[name])
        if current_error and (not previous_error or previous_error[0] != current_error[0]):
            return None
    return dict(fixed=sorted(prior.keys()-now.keys()), remaining=sorted(now))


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
