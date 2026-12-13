"""Comparable evidence from the public pytest observation only."""

import re


def failed_cases(result):
    """Return all named failures, or None if the reported set is ambiguous."""
    cases = result.get("failure_cases", ())
    count = result.get("collected")
    if (result.get("status") != "failed" or result.get("returncode") != 1
            or not count or count != result.get("junit_case_records")
            or not result.get("case_set_sha256") or not cases or len(cases) != result.get("failed")
            or len(cases) + result.get("passed", 0) != count
            or any(result.get(key) for key in ("errors", "timed_out", "skipped"))):
        return None
    failures = {}
    for case in cases:
        name = case.get("name")
        detail = case.get("diagnostic", {})
        if (not name or name in failures or not detail.get("complete")
                or not (detail.get("body") or detail.get("exception"))):
            return None
        failures[name] = detail
    return failures


def warning_assertion(result):
    """Only recognize unchanged exit-code assertions from complete diagnostics."""
    failures = failed_cases(result)
    if not failures or len(failures) != 1:
        return None
    name, = failures
    detail = failures[name]
    if detail.get("exception") or result["failure_cases"][0].get("clipped"):
        return None
    assertion = re.search(r"\bassert (-?[1-9]\d*) == 0$", detail["body"])
    if not assertion:
        return None
    warnings = detail.get("warnings") or []
    if not warnings and not re.fullmatch(r"(?:AssertionError: )?assert -?[1-9]\d* == 0", detail["body"]):
        return None
    return dict(cases=result["case_set_sha256"], name=name, assertion=assertion[0],
                warnings=[line.partition("WARNING:")[2].strip() for line in warnings])


def lost_warning(before, after):
    return bool(before and after and before["warnings"] and all(before["warnings"])
                and not after["warnings"] and dict(before, warnings=[]) == after)
