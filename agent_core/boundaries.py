"""Bounded evidence about producer/consumer mismatches in public observations."""

import ast
import re
import textwrap

from contracts.public_cases import failed_cases
from .consumer import _function, _parse
from .repair import _edit_fragments


def caller_excerpt(chain, lines):
    """Provide an edit anchor only for a revalidated, contiguous caller window."""
    at, end = chain["caller"], chain["caller_use"]
    if not at < end <= at+16 or not all(i in lines for i in range(at, end+1)):
        return ""
    start = at
    for i in range(at-1, max(0, at-7), -1):
        if i not in lines:
            break
        if lines[i].lstrip().startswith("def "):
            start = i
            break
    snippet = "\n".join(lines[i] for i in range(start, end+1))
    if len(snippet) > 800 or any(len(row) >= 500 for row in snippet.splitlines()):
        return ""
    return (f"\n已核实上层入口 {chain['path']} 第 {start}–{end} 行片段\n{snippet}\n"
            "核对两处职责。双向分派在构造时保留可判定结果，未知时检查上层继续运算的类型前提。"
            "确认普通输入仍正常，代入后仍可得到不同结论。")


def _methods(source):
    """Extract complete method blocks from an edit with possibly clipped context."""
    rows = source.splitlines()
    for i, line in enumerate(rows):
        if not re.match(r"\s*def \w+\(", line):
            continue
        indent = len(line)-len(line.lstrip())
        end = i+1
        while end < len(rows):
            row = rows[end]
            if row.strip() and len(row)-len(row.lstrip()) <= indent:
                break
            end += 1
        tree = _parse(textwrap.dedent("\n".join(rows[i:end])))
        if tree and len(tree.body) == 1 and isinstance(tree.body[0], ast.FunctionDef):
            yield tree.body[0]


def iteration_risk(action, sources, allowed):
    """New binary method passing raw iterated items into a peer's private protocol."""
    path = action.args.get("path")
    if (action.tool not in {"replace_text", "edit_lines"} or not isinstance(path, str)
            or not path.endswith(".py") or path not in sources or not allowed(path)):
        return None
    lines = sources[path]
    fragments = _edit_fragments(action, path, lines)
    if not fragments or max(map(len, fragments)) > 12000:
        return None
    old, new = fragments
    methods = [fn for fn in _methods(new) if not re.search(r"\bdef\s+"+re.escape(fn.name)+r"\(", old)]
    if len(methods) != 1:
        return None
    fn, = methods
    args = fn.args
    if (len(args.args) != 2 or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg
            or args.args[1].annotation or args.args[0].arg != "self"):
        return None
    peer = args.args[1].arg
    nodes = list(ast.walk(fn))
    if (sum(isinstance(n, ast.Name) and n.id == peer for n in nodes) != 1
            or any(isinstance(n, (ast.Lambda, ast.AsyncFunctionDef, ast.ClassDef))
                   or isinstance(n, ast.FunctionDef) and n is not fn for n in nodes)):
        return None
    candidates = []
    for expr in nodes:
        if not isinstance(expr, (ast.GeneratorExp, ast.ListComp)) or len(expr.generators) != 1:
            continue
        gen, = expr.generators
        call = expr.elt
        if (gen.ifs or gen.is_async or not isinstance(gen.target, ast.Name)
                or not isinstance(gen.iter, ast.Name) or gen.iter.id != "self"
                or not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute)
                or not isinstance(call.func.value, ast.Name) or call.func.value.id != peer
                or not re.fullmatch(r"_[a-zA-Z]\w*", call.func.attr) or call.keywords or len(call.args) != 1
                or not isinstance(call.args[0], ast.Name) or call.args[0].id != gen.target.id):
            continue
        candidates.append(call.func.attr)
    if len(candidates) != 1:
        return None
    method, = candidates
    # An already observed implementation supplies a reason to challenge, not a type inference.
    original = old.splitlines()
    if not original or len(original) > 100:
        return None
    anchors = [n for n, line in lines.items() if line == original[0]
               and all(lines.get(n+i) == row for i, row in enumerate(original))]
    if len(anchors) != 1:
        return None
    anchor, = anchors
    window = {i: row for i,row in lines.items() if abs(i-anchor) <= 100}
    seen = {}
    for name in (method, "__iter__"):
        matches = [i for i,line in window.items() if re.match(r"\s+def "+re.escape(name)+r"\(", line)]
        if len(matches) != 1:
            return None
        seen[name] = matches[0]
    start = seen[method]
    points = [start, seen["__iter__"], anchor]
    if any(n not in lines or re.match(r"\s*class\s", lines[n]) for n in range(min(points), max(points)+1)):
        return None
    impl = _function(lines, dict(function=method, line=start+1))
    if not impl or len(impl.args.args) != 2:
        return None
    arg = impl.args.args[1].arg
    first = next((s for s in impl.body if not isinstance(s, ast.Expr)), None)
    if (not isinstance(first, ast.If) or not isinstance(first.test, ast.Attribute)
            or not isinstance(first.test.value, ast.Name) or first.test.value.id != arg):
        return None
    return dict(path=path, function=fn.name, peer=peer, method=method, site=first.lineno,
                attribute=first.test.attr, iterator=seen["__iter__"])


def lookup_context(lines, line):
    """Find a visible keyed lookup upstream of a missing-key diagnostic."""
    handlers = [i for i in range(max(1, line-12), line)
                if lines.get(i, "").strip() == "except KeyError:"]
    if len(handlers) != 1:
        return None
    handler, = handlers
    hits = []
    for i in range(handler-1, max(0, handler-32), -1):
        if i not in lines or len(lines[i]) >= 500 or lines[i].strip().startswith("except "):
            break
        if lines[i].strip() == "try:":
            break
        match = re.fullmatch(r"\s*\w+\s*=\s*((?:\w+\.)*\w+)\[(\w+)\]\.\w+\(\)\s*", lines[i])
        if match:
            hits.append(dict(lookup=match[1], key=match[2], line=i, handler=handler))
    return hits[0] if len(hits) == 1 and all(n in lines for n in range(handler, line+1)) else None


_LOCAL = re.compile(r"((?:[\w-]+/)*[\w-]+\.py):([1-9]\d{0,6}): in ([\w.<>]+)")
_EXTERNAL = re.compile(r"(?:[a-zA-Z]:)?/[^:\n]+\.py:[1-9]\d{0,6}: in [\w.<>]+")


def type_boundary(result, target, changed, allowed):
    """Read only the last local call before a terminal external TypeError.

    Absolute frames can delimit the suffix but never supply a read path.
    """
    cases = failed_cases(result)
    paths = target.get("paths", ())
    if (not cases or len(cases) != 1 or len(paths) != 1 or result.get("truncated")
            or result["failure_cases"][0].get("clipped")):
        return None
    case, = cases
    detail = cases[case]
    error = detail.get("exception") or ""
    if not re.fullmatch(r"TypeError: [^\r\n]{1,400}", error) or detail.get("warnings"):
        return None
    text = result.get("stdout")
    if not isinstance(text, str):
        return None
    parts = re.split(r"(?m)^=+ FAILURES =+\s*$", text)
    if len(parts) != 2:
        return None
    block = re.split(r"(?m)^(?:===|---)", parts[1], maxsplit=1)[0].strip().splitlines()
    if not 6 <= len(block) <= 160 or block[-1].strip() != "E   " + error:
        return None
    header = re.fullmatch(r"_+ (.+) _+", block[0])
    path, _, node = paths[0].partition("::")
    if (not header or not case.endswith("." + header[1]) or not node
            or header[1] != node.replace("::", ".")):
        return None
    local = []
    external = False
    for i, raw in enumerate(block[1:-1], 1):
        if not raw.strip() or raw.startswith("    "):
            continue
        row = raw.replace("\\", "/")
        if _EXTERNAL.fullmatch(row):
            external = True
            continue
        match = _LOCAL.fullmatch(row)
        if external or not match or not block[i+1].startswith("    "):
            return None
        local.append((match[1], int(match[2]), match[3], block[i+1].strip()))
    if (not external or len(local) < 2 or local[0][0] != path.removeprefix("./")
            or local[0][2] != node.split("::")[-1].partition("[")[0]):
        return None
    source, line, func, statement = local[-1]
    if (source not in changed or not allowed(source) or not 1 <= len(statement) <= 240
            or "(" not in statement):
        return None
    return dict(path=source, line=line, function=func, statement=statement, error=error,
                case=case, cases=result["case_set_sha256"])
