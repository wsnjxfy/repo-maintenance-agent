"""Look up an indexing method used by a public example, within its known package."""

import ast
import re

from .agent import Action
from .consumer import _parse


def index_method(result):
    rows = result.get("lines", ())
    if (not rows or len(rows) > 200 or result.get("total_lines") != len(rows) or result.get("truncated")
            or any(r["line"] != i or len(r["text"]) >= 500 for i, r in enumerate(rows, 1))):
        return None
    tree = _parse("\n".join(r["text"] for r in rows))
    if not tree:
        return None
    found = []
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        for index in ast.walk(fn):
            if not isinstance(index, ast.Subscript):
                continue
            for call in ast.walk(index.slice):
                if (not isinstance(call, ast.Call) or call.args or call.keywords
                        or not isinstance(call.func, ast.Attribute) or not isinstance(call.func.value, ast.Name)):
                    continue
                receiver = call.func.value.id
                if (not call.func.attr.isascii() or len(call.func.attr) > 80
                        or any((isinstance(n, ast.arg) and n.arg == receiver)
                               or (isinstance(n, ast.Name) and n.id == receiver and isinstance(n.ctx, ast.Del))
                               or (isinstance(n, ast.alias) and (n.asname or n.name) == receiver)
                               for n in ast.walk(fn))):
                    continue
                bindings = [n for n in ast.walk(fn) if isinstance(n, ast.Name)
                            and n.id == receiver and isinstance(n.ctx, ast.Store)]
                if len(bindings) != 1:
                    continue
                for stmt in fn.body:
                    if (not isinstance(stmt, ast.Assign) or stmt.targets != bindings
                            or stmt.lineno >= call.lineno):
                        continue
                    value = stmt.value
                    while isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute):
                        value = value.func.value
                    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
                        found.append((value.func.id, call.func.attr))
    return found[0] if len(found) == 1 else None


def method_search(index, args, result, allowed):
    scope = args.get("path", "")
    defs = result.get("definitions", ())
    if (not index or args.get("symbol") != index[0] or len(defs) != 1 or result.get("definition_count") != 1
            or defs[0].get("kind") != "class" or not re.fullmatch(r"\w+(?:/\w+)*", scope)
            or not defs[0]["path"].startswith(scope+"/") or not allowed(defs[0]["path"])):
        return None
    return Action("search_regex", dict(pattern=r"^\s*def\s+"+re.escape(index[1])+r"\s*\(", path=scope, limit=3),
                  "定位公开索引方法")


def text_class_search(index, args, result, allowed):
    """A plain text search can also identify an unambiguous in-package class."""
    hits = result.get("matches", ())
    if (not index or len(hits) != 1 or result.get("total") != 1 or result.get("truncated")
            or not re.fullmatch(r"class\s+" + re.escape(index[0]) + r"\s*\(?", args.get("query", ""))
            or not re.match(r"^class\s+" + re.escape(index[0]) + r"\s*[:(]", hits[0]["text"])):
        return None
    scope = dict(path=args.get("path", ""), symbol=index[0])
    definition = dict(definition_count=1, definitions=[dict(path=hits[0]["path"], kind="class")])
    return method_search(index, scope, definition, allowed)


def method_read(search, result, allowed):
    hits = result.get("matches", ())
    if len(hits) != 1 or result.get("total") != 1 or result.get("truncated"):
        return None
    hit = hits[0]
    path, line = hit["path"], hit["line"]
    if (not path.startswith(search.args["path"]+"/") or not allowed(path)
            or type(line) is not int or line < 1 or not re.match(search.args["pattern"], hit["text"])):
        return None
    return Action("read_lines", dict(path=path, start=max(1, line-10), end=line+90), "核对索引方法与变换入口")
