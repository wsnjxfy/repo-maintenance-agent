"""Bounded public evidence for an early return and a related dispatch table."""

import ast
from dataclasses import dataclass
import re
import textwrap

from .consumer import _function, _parse


@dataclass
class ReturnedValue:
    evidence: dict
    lines: dict

    def current(self, observed, allowed):
        path = self.evidence["path"]
        rows = observed.get(path, {})
        return allowed(path) and all(rows.get(i, text) == text for i, text in self.lines.items())

    def advice(self):
        hit = self.evidence
        snippet = "\n".join(self.lines.values())
        return (f"复核上层继续运算。{hit['path']} 内层第 {hit['return_line']} 行可能返回未决对象，"
                f"外层第 {hit['caller']} 行接收为 {hit['result']}，第 {hit['caller_use']} 行继续调用 "
                f"{hit['operation']}。以下为按实际编辑行差换算的未改动上层片段。\n{snippet}\n"
                "在父类调用后检查已判定结果和未决对象分别会走哪条分支。"
                "仅在后续运算不适用时保留未决结果，避免改变普通算术、吞掉异常或一律返回原值。"
                "核对单个未知量分别代入两值，先化简再代入与先代入再化简是否一致。")


def _guarded_return(inserted, origin):
    """Match a guard on both fields used by the original binary operation."""
    statement = _parse(origin.strip())
    block = _parse(textwrap.dedent("\n".join(inserted)))
    if not statement or not block or len(statement.body) != 1 or not block.body:
        return None
    assign = statement.body[0]
    if not isinstance(assign, ast.Assign) or not isinstance(assign.value, ast.BinOp):
        return None
    left, right = assign.value.left, assign.value.right
    if (not all(isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) for n in (left, right))
            or left.value.id != right.value.id or left.attr == right.attr):
        return None
    receiver = left.value.id
    branch = block.body[-1]
    if (not isinstance(branch, ast.If) or branch.orelse or not isinstance(branch.test, ast.BoolOp)
            or not isinstance(branch.test.op, ast.And)
            or not all(isinstance(n, (ast.Import, ast.ImportFrom)) for n in block.body[:-1])):
        return None
    exit_node = branch.body[-1]
    if (not isinstance(exit_node, ast.Return) or not isinstance(exit_node.value, ast.Name)
            or exit_node.value.id != receiver):
        return None
    if any((isinstance(n, ast.Name) and n.id == receiver and not isinstance(n.ctx, ast.Load))
           or (isinstance(n, ast.alias) and (n.asname or n.name.split(".")[0]) in {receiver, "*"})
           or isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef, ast.Yield, ast.YieldFrom))
           for n in ast.walk(block)):
        return None
    fields = {v.args[0].attr for v in branch.test.values
              if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == "isinstance"
              and len(v.args) == 2 and isinstance(v.args[0], ast.Attribute)
              and isinstance(v.args[0].value, ast.Name) and v.args[0].value.id == receiver}
    if {left.attr, right.attr} <= fields:
        return exit_node.lineno
    return None


def returned_value(action, consumer, chain, rows, change, step):
    """Only keep an unchanged caller suffix after a proven, pure insertion before it."""
    at = chain["computed"]
    delta = change.get("delta")
    if (action.tool != "replace_text" or action.args.get("path") != chain["path"]
            or type(delta) is not int or not 1 <= delta <= 40 or change.get("start") != at
            or change.get("end") != at-1 or change.get("truncated", True) or change.get("findings")
            or at >= chain["caller"] or consumer["caller"]["path"] != chain["path"]):
        return None
    old, new = (action.args[k].splitlines() for k in ("old", "new"))
    if not old or len(old) > 60 or len(new) != len(old)+delta:
        return None
    starts = [i for i in rows if i <= at < i+len(old)
              and all(len(text) < 500 and rows.get(i+j) == text for j,text in enumerate(old))]
    if len(starts) != 1:
        return None
    offset = at-starts[0]
    if old != new[:offset]+new[offset+delta:]:
        return None
    line = _guarded_return(new[offset:offset+delta], rows[at])
    caller = _function(rows, consumer["caller"])
    if not line or not caller or caller.lineno <= at or chain["caller"]-caller.lineno > 10:
        return None
    end = chain["caller_use"]
    if end+1 in rows and rows[end].rstrip().endswith("("):
        end += 1
    snippet = {i+delta:rows[i] for i in range(caller.lineno, end+1) if i in rows}
    if (len(snippet) != end-caller.lineno+1 or sum(map(len, snippet.values())) > 1100
            or any(len(row) >= 500 for row in snippet.values())):
        return None
    hit = dict(path=chain["path"], step=step, return_line=at+line-1, delta=delta,
               caller=chain["caller"]+delta, caller_use=chain["caller_use"]+delta,
               operation=chain["operation"], result=chain["result"])
    return ReturnedValue(hit, snippet)


def _registry(tree):
    rules = {}
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        for dec in fn.decorator_list:
            if not (isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name) and dec.func.id == "dispatch"):
                continue
            if (len(fn.decorator_list) != 1 or len(dec.args) != 2 or dec.keywords
                    or not all(isinstance(n, ast.Name) for n in dec.args)):
                return None
            pair = tuple(n.id for n in dec.args)
            if pair in rules:
                return None
            rules[pair] = fn
    return rules


def _forced_calls(fn):
    """A builtin reduction directly consumes a method call on each iteration."""
    found = set()
    for node in ast.walk(fn):
        if (not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name)
                or node.func.id not in {"all", "any"} or node.keywords or len(node.args) != 1
                or not isinstance(node.args[0], (ast.GeneratorExp, ast.ListComp))):
            continue
        comp = node.args[0]
        call = comp.elt
        if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and len(call.args) == 1 and isinstance(call.args[0], ast.Name)
                and len(comp.generators) == 1 and isinstance(comp.generators[0].target, ast.Name)
                and comp.generators[0].target.id == call.args[0].id):
            found.add((node.func.id, call.func.attr))
    return found


def registry_risk(action, types, rows, total, *, names, truth):
    """Compare complete old and proposed tables. Do not infer a registry from one example."""
    if (action.tool not in {"replace_text", "edit_lines"} or type(total) is not int or not 3 <= total <= 300
            or len(types) != 2 or types[0] == types[1] or set(rows) != set(range(1, total+1))
            or any(len(line) >= 500 for line in rows.values())):
        return None
    args = action.args
    lines = [rows[i] for i in range(1, total+1)]
    source = "\n".join(lines)+"\n"
    if len(source) + len(args["new"]) > 50000:
        return None
    if action.tool == "replace_text":
        old = args["old"].replace("\r\n", "\n")
        if not old or source.count(old) != 1:
            return None
        proposed = source.replace(old, args["new"])
    else:
        if not 1 <= args["start"] <= args["end"] <= total:
            return None
        proposed = "\n".join(lines[:args["start"]-1]+args["new"].splitlines()+lines[args["end"]:])
    before, after = _parse(source), _parse(proposed)
    if not before or not after:
        return None
    prior, current = _registry(before), _registry(after)
    pair = {tuple(types), tuple(reversed(types))}
    if (not prior or not current or len(prior) < 3 or len({fn.name for fn in prior.values()}) != 1
            or current.keys()-prior.keys() != pair or not prior.keys() <= current.keys()
            or any(current[k].name != fn.name for k,fn in prior.items())):
        return None
    example = next(iter(prior.values()))
    missing = sorted({current[p].name for p in pair if current[p].name != example.name})
    hit = dict(path=args["path"], handler=example.name, line=example.lineno)
    if names and missing:
        hit["different"] = missing
    if truth:
        calls = set().union(*(_forced_calls(current[p]) for p in pair))
        unknown = any(isinstance(n, ast.Return) and isinstance(n.value, ast.Constant) and n.value.value is None
                      for fn in prior.values() for n in ast.walk(fn))
        shadow = {n.id for n in ast.walk(after) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        shadow.update(n.arg for n in ast.walk(after) if isinstance(n, ast.arg))
        shadow.update(n.name for n in ast.walk(after) if isinstance(n, (ast.ClassDef, ast.FunctionDef)))
        shadow.update(n.asname or n.name for n in ast.walk(after) if isinstance(n, ast.alias))
        if calls and unknown and "*" not in shadow and not {x[0] for x in calls} & shadow:
            hit["reductions"] = sorted(f"{outer}({inner}(...))" for outer,inner in calls)[:3]
            hit["imports"] = sorted({n.asname or n.name for n in ast.walk(before) if isinstance(n, ast.alias)
                                     and re.search(r"(?:fuzzy|tri_|unknown)", n.name, re.I)})[:5]
    return hit if "different" in hit or "reductions" in hit else None
