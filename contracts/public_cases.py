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


def residual(result):
    cases = failed_cases(result)
    if not cases or any(c.get("clipped") for c in result["failure_cases"]):
        return None
    return dict(cases=result["case_set_sha256"], passed=result.get("passed", 0),
                failures={name: (detail.get("exception") or detail["body"])[:500]
                          for name, detail in cases.items()})


def progress(before, after):
    """Compare only complete public runs with the same case identities."""
    if not before or not after or before["cases"] != after["cases"]:
        return None
    prior, now = before["failures"], after["failures"]
    if not now.keys() < prior.keys() or after["passed"] - before["passed"] != len(prior)-len(now):
        return None
    for name in now:
        previous_error = re.match(r"\w+(?:Error|Exception):", prior[name])
        current_error = re.match(r"\w+(?:Error|Exception):", now[name])
        if current_error and (not previous_error or previous_error[0] != current_error[0]):
            return None
    return dict(fixed=sorted(prior.keys()-now.keys()), remaining=sorted(now))


_FRAME = re.compile(r"((?:[\w-]+/)*[\w-]+\.py):([1-9]\d{0,6}): in ([\w.<>]+)")


def exception_trace(result, target, *, mixed=False):
    """Correlate one pytest short traceback with its own public JUnit exception.

    Frame strings are evidence only. Callers must still enforce path visibility.
    """
    cases = failed_cases(result)
    if (not cases or result.get("truncated") or any(c.get("clipped") for c in result["failure_cases"])
            or (not mixed and len(cases) != 1)):
        return None
    exceptions = [name for name, detail in cases.items() if detail.get("exception")]
    if len(exceptions) != 1:
        return None
    name, = exceptions
    error = cases[name].get("exception") or ""
    kind = re.match(r"(\w+(?:Error|Exception)):", error)
    text = result.get("stdout")
    if not kind or not isinstance(text, str) or "\n" in error:
        return None
    parts = re.split(r"(?m)^=+ FAILURES =+\s*$", text)
    if len(parts) != 2:
        return None
    block = re.split(r"(?m)^(?:===|---)", parts[1], maxsplit=1)[0].strip().splitlines()
    if mixed:
        # A second failure may not contribute frames to the selected traceback.
        # Require a bijection, even if several classes share a test method name.
        blocks = {}
        current = None
        for line in block:
            title = re.fullmatch(r"_+ (.+) _+", line)
            if title:
                matches = [case for case in cases if case.endswith("." + title[1])]
                if len(matches) != 1 or matches[0] in blocks:
                    return None
                current = matches[0]
                blocks[current] = []
            if current is None:
                return None
            blocks[current].append(line)
        if blocks.keys() != cases.keys():
            return None
        block = blocks[name]
    if len(block) < 4 or len(block) > 160:
        return None
    header = re.fullmatch(r"_+ (.+) _+", block[0])
    if not header or not name.endswith("." + header[1]) or block[-1].strip() != "E   " + error:
        return None
    frames = []
    for line in block[1:-1]:
        if line.startswith("    ") or not line.strip():
            continue
        match = _FRAME.fullmatch(line.replace("\\", "/"))
        if not match:
            return None
        frames.append(dict(path=match[1], line=int(match[2]), function=match[3]))
    path, _, node = target.partition("::")
    if (len(frames) < 2 or frames[0]["path"] != path.removeprefix("./")
            or mixed and frames[0]["function"] != header[1].partition("[")[0].split(".")[-1]
            or node and frames[0]["function"] != node.split("::")[-1].partition("[")[0]):
        return None
    return dict(case=name, cases=result["case_set_sha256"], kind=kind[1], frames=frames[1:])


def changed_exception(before, after, changed):
    """Find the first new frame in a changed file below a shared caller."""
    if (not before or not after or before["kind"] == after["kind"]
            or before["case"] != after["case"] or before["cases"] != after["cases"]):
        return None
    old = before["frames"]
    shared = False
    for frame in after["frames"]:
        if frame in old:
            shared = True
        elif shared and frame["path"] in changed:
            return frame
    return None
