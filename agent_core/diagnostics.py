"""Match public failures and rank literal evidence in observed source only."""

import re

from contracts.public_cases import failed_cases


def parameter_group(result):
    """Uniform failures of one parameterized test with complete diagnostics."""
    failures = failed_cases(result)
    if not failures or len(failures) < 2:
        return None
    bases = {name.partition("[")[0] for name in failures}
    if len(bases) != 1 or any(not re.fullmatch(r"[^\[]+\[[^\[\]]+\]", n) for n in failures):
        return None
    errors = set()
    bodies = set()
    for detail in failures.values():
        if detail.get("warnings"):
            return None
        errors.add(detail.get("exception"))
        bodies.add(detail.get("body"))
    if len(errors) != 1:
        return None
    error, = errors
    if error:
        # The rendered traceback can be clipped even when the independently
        # extracted JUnit exception is complete. Never compare the clipped text.
        if not re.fullmatch(r"\w+(?:Error|Exception): .+", error):
            return None
        kind, payload = "exception", error
    elif len(bodies) == 1 and signature(result):
        kind, payload = "assertion", bodies.pop()
        if not payload or not re.search(r"\b(?:assert|AssertionError)[: ]", payload):
            return None
    else:
        return None
    return dict(cases=result["case_set_sha256"], failed=sorted(failures),
                passed=result.get("passed", 0), kind=kind, payload=payload)


def public_evidence(result):
    """Only unambiguous single-case failures can establish an A -> B -> A transition."""
    failures = result.get("failure_cases", ())
    count = result.get("junit_case_records")
    if (result.get("status") != "failed" or result.get("returncode") != 1
            or not result.get("case_set_sha256") or not count or count != result.get("collected")
            or result.get("failed") != 1 or len(failures) != 1 or result.get("passed", 0) + 1 != count
            or any(result.get(key) for key in ("errors", "timed_out", "skipped"))):
        return None
    failure = failures[0]
    detail = failure.get("diagnostic", {})
    if not detail.get("complete") or not failure.get("name"):
        return None
    error, warnings = detail.get("exception"), detail.get("warnings")
    if error and not warnings:
        kind, payload = "exception", _normalize(error)
    elif not error and detail.get("body") and signature(result):
        kind, payload = "assertion", _normalize(detail["body"])
    else:
        return None
    return dict(cases=result["case_set_sha256"], failed=failure["name"], kind=kind, payload=payload)


def restored(baseline, blocked, current):
    return bool(baseline and blocked and current and baseline == current
                and baseline["kind"] == "assertion" and blocked["kind"] == "exception"
                and blocked["cases"] == current["cases"] and blocked["failed"] == current["failed"]
                and blocked.get("passed") == current.get("passed"))


def _normalize(text):
    text = re.sub(r"(?:[A-Za-z]:)?[/\\](?:[^\s/\\]+[/\\])+([^\s/\\:]+:\d+)", r"\1", text)
    text = re.sub(r"(?i)(?:[A-Z]:[/\\]|/)(?:[^\s/\\]+[/\\])*?(?:tmp|temp|pytest-\d+)[/\\]"
                  r"(?:[^\s/\\]+[/\\])+([^/\\\s'\"]+\.\w+)", r"\1", text)
    return re.sub(r"(\.[\w]+):\d+(?::\d+)?(?=:|\s|$)", r"\1", text)


def signature(result):
    cases = result.get("failure_cases", ())
    if (not cases or len(cases) != result.get("failed") or result.get("skipped")
            or result.get("collected") == 0 or result.get("errors") or result.get("timed_out")
            or result.get("status") != "failed" or result.get("returncode") != 1
            or result.get("junit_case_records") != len(cases) + result.get("passed", 0)):
        return []
    entries = []
    for case in cases:
        text = case.get("message", "").strip()
        if not case.get("name") or case.get("clipped"):
            return []
        text = _normalize(text)
        if not re.search(r"\b(?:WARNING|AssertionError|assert)\b[: ]+\S", text):
            return []
        entries.append([case["name"], text])
    return sorted(entries)


def locate(entries, sources, *, limit=5):
    hits = []
    for path, lines in sources.items():
        for number, text in lines.items():
            for literal in re.findall(r'''['"]([^'"]{10,})['"]''', text):
                stem = re.split(r"%[srd]|\{[^}]*\}", literal)[0].strip()
                if len(stem) < 10 or (entries is not None and not any(stem in message for _, message in entries)):
                    continue
                nearby = range(max(1, number - 4), number + 6)
                emit = next((index for index in sorted(nearby, key=lambda index: abs(index - number))
                             if re.search(r"\b(?:warn(?:ing)?|error|raise|assert)\b", lines.get(index, ""))), None)
                hits.append(dict(path=path, line=number, literal=stem, emit_line=emit))
    return sorted(hits, key=lambda hit: (not hit["emit_line"], -len(hit["literal"]),
                                         hit["path"], hit["line"]))[:limit]


class SourceMemory:
    """Read observations only. Stale locations can select a window, never supply edit text."""

    def __init__(self):
        self.current = {}
        self.hints = {}

    def remember(self, path, lines):
        self.current.setdefault(path, {}).update((row["line"], row["text"][:500]) for row in lines[:1000])
        seen = {row["line"] for row in lines[:1000]}
        self.hints[path] = [hit for hit in self.hints.get(path, ()) if hit["line"] not in seen]

    def invalidate(self, path, revision, change):
        lines = self.current.pop(path, {})
        hints = self.hints.get(path, [])
        if lines:
            # Only retain template stems and coordinates, never a buffer of obsolete lines.
            hits = locate(None, {path: lines}, limit=128)
            hints = [dict(hit, revision=revision, stale=True) for hit in hits] + hints
        start, end, delta = (change.get(key) for key in ("start", "end", "delta"))
        for hit in hints:
            if delta is not None:
                for key in ("line", "emit_line"):
                    n = hit[key]
                    if n and n > end:
                        hit[key] = max(1, n + delta)
                    elif n and start <= n <= end:
                        hit["approximate"] = True
                        hit[key] = max(start, min(n, end + delta))
            else:
                hit["approximate"] = True
        self.hints[path] = hints[:128]

    def rank(self, entries, changed, allowed, include_hints=True, *, refresh_changed=False):
        hits = locate(entries, self.current, limit=64)
        if include_hints:
            for hints in self.hints.values():
                hits.extend(hit for hit in hints if any(hit["literal"] in msg for _, msg in entries))
        hits = [dict(hit, recently_edited=hit["path"] in changed) for hit in hits if allowed(hit["path"])]
        # A repeated diagnostic can indicate that the last edit was downstream.
        # After an intervening exception, first restore context at the changed emitter.
        return sorted(hits, key=lambda hit: (not hit["emit_line"], -len(hit["literal"]),
                                             hit["recently_edited"] != refresh_changed,
                                             bool(hit.get("stale")), bool(hit.get("approximate")),
                                             hit["path"], hit["line"]))[:5]

    def links(self):
        """Bounded definition/use hints, without assuming that a name proves a call edge."""
        definitions, uses = {}, {}
        for path, lines in self.current.items():
            for number, line in lines.items():
                definition = re.match(r"\s*(?:async\s+)?(?:def|class)\s+([A-Za-z_]\w{3,})", line)
                if definition:
                    definitions.setdefault(definition[1], (path, number))
                else:
                    for symbol in re.findall(r"\b([A-Za-z_]\w{3,})\s*\(", line):
                        uses.setdefault(symbol, {})[path] = number
        return [(name, path, line, other, n) for name, (path, line) in definitions.items()
                for other, n in uses.get(name, {}).items() if other != path][:3]
