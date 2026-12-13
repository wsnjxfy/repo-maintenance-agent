"""Task registry: one entry per runnable task, shared by CLI and web portal.

Each entry knows how to *build* its Task object, which tools and policies make
sense for it, and how to *preflight* the environment (data files, interpreter,
API keys) before a run is launched. Adding a new sample = adding one entry here;
the portal's task dropdown and tool grid grow automatically.

This module sits at the orchestration layer (a peer of ``run.py``): it may import
across the task packages, which the restricted layers may not.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
import os
import shutil
import subprocess
import sys
from typing import Callable

from agent_core.llm import ENV_PATH, load_env
from experiments.repo_split.specs import PACK_NAME, TOOLSET as SPLIT_TOOLSET, load_specs
from experiments.verified_samples.specs import SAMPLES
from tools.toolsets import tool_names

REPO_ROOT = Path(__file__).resolve().parents[1]


@dataclass
class Check:
    """One preflight line item rendered as a green/red badge in the UI."""

    name: str
    ok: bool
    detail: str = ""

    def asdict(self):
        return {"name": self.name, "ok": self.ok, "detail": self.detail}


@dataclass
class TaskEntry:
    task_id: str
    title: str
    toolset: str
    default_tools: list
    policies: list
    build: Callable
    preflight: Callable
    edit_tools: tuple = ("replace_text", "apply_patch", "create_file", "edit_lines")
    notes: str = ""
    reference_policy: Callable | None = None
    group: str | None = None
    locked_toolset: bool = False
    source_file_count: int | None = None

    def asdict(self):
        return {
            "task_id": self.task_id,
            "title": self.title,
            "toolset": self.toolset,
            "default_tools": list(self.default_tools),
            "policies": list(self.policies),
            "notes": self.notes,
            "group": self.group,
            "locked_toolset": self.locked_toolset,
            "source_file_count": self.source_file_count,
        }


# --- shared preflight helpers -----------------------------------------------

def _python_has_pytest(python) -> Check:
    try:
        result = subprocess.run([str(python), "-c", "import pytest"],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        return Check("python 可运行 pytest", False, f"{type(exc).__name__}: {exc}")
    ok = result.returncode == 0
    detail = str(python) if ok else result.stdout.decode("utf-8", "replace")[:300]
    return Check("python 可运行 pytest", ok, detail)


def _git_value(options) -> str:
    """Return an executable path when possible; fall back to the command name."""
    return str(options.get("git") or shutil.which("git") or "git")


def _git_check(options) -> Check:
    value = _git_value(options)
    found = shutil.which(value) or (value if Path(value).is_file() else None)
    return Check("git 可执行", bool(found), str(found or value))


def _env_keys_present(require_prices: bool) -> list:
    load_env(ENV_PATH)
    import os
    checks = []
    for key in ("LLM_API_KEY", "LLM_MODEL"):
        present = bool(os.environ.get(key))
        checks.append(Check(f".env {key}", present, "已设置" if present else "缺失"))
    if require_prices:
        for key in ("LLM_PRICE_INPUT", "LLM_PRICE_OUTPUT"):
            value = os.environ.get(key)
            ok = value not in (None, "", "0")
            checks.append(Check(f".env {key}", ok,
                                "预算模式需要正价格" if not ok else value))
    return checks


# --- toy --------------------------------------------------------------------

def _build_toy(options):
    from mvp.toy_task import ToyTask
    return ToyTask(git=_git_value(options))


def _preflight_toy(options):
    from mvp.evaluation.demo_eval import FIXTURE
    checks = [_git_check(options),
              _python_has_pytest(sys.executable),
              Check("测试样例目录", FIXTURE.is_dir(), str(FIXTURE))]
    if options.get("policy") == "llm":
        checks += _env_keys_present(require_prices=bool(options.get("budget_usd")))
    return [c.asdict() for c in checks]


# --- sphinx-7462 ------------------------------------------------------------

DEFAULT_SPHINX_DATA = REPO_ROOT / "data" / "sphinx-doc__sphinx-7462"


def _venv_python(base):
    return Path(base) / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _default_venv_python():
    override = os.environ.get("SPHINX_PYTHON")
    if override:
        return Path(override)
    candidates = [
        REPO_ROOT / "experiments" / "sphinx_7462" / ".venv39",
        REPO_ROOT / ".venv39",
    ]
    for base in candidates:
        candidate = _venv_python(base)
        if candidate.is_file():
            return candidate
    # Keep a deterministic missing path so preflight shows a useful red badge.
    return _venv_python(candidates[0])


DEFAULT_VENV_PYTHON = _default_venv_python()


def _sphinx_paths(options):
    data_dir = Path(options.get("data_dir") or DEFAULT_SPHINX_DATA)
    return {
        "source_archive": Path(options.get("source_archive") or data_dir / "sphinx-base.tar.gz"),
        "record_path": Path(options.get("record_path") or data_dir / "record.json"),
        "review_manifest": Path(options.get("review_manifest") or data_dir / "review.json"),
        "reference_patch": Path(options.get("reference_patch") or data_dir / "reference.patch"),
        "python": Path(options.get("python") or DEFAULT_VENV_PYTHON),
        "git": _git_value(options),
    }


def _build_sphinx(options):
    from experiments.sphinx_7462.task import SphinxTask
    paths = _sphinx_paths(options)
    return SphinxTask(
        source_archive=paths["source_archive"],
        record_path=paths["record_path"],
        review_manifest=paths["review_manifest"],
        python=paths["python"],
        git=paths["git"],
        skip_env_probe=bool(options.get("skip_env_probe")),
    )


def _preflight_sphinx(options):
    paths = _sphinx_paths(options)
    checks = [
        Check("sphinx-base.tar.gz", paths["source_archive"].is_file(),
              str(paths["source_archive"])),
        Check("record.json", paths["record_path"].is_file(), str(paths["record_path"])),
        Check("review.json", paths["review_manifest"].is_file(),
              str(paths["review_manifest"])),
        Check("reference.patch", paths["reference_patch"].is_file(),
              str(paths["reference_patch"])),
        _git_check(options),
        _python_has_pytest(paths["python"]),
    ]
    if options.get("policy") == "llm":
        checks += _env_keys_present(require_prices=bool(options.get("budget_usd")))
    return [c.asdict() for c in checks]


def _sphinx_reference(task, options):
    from experiments.sphinx_7462.oracle import ReferencePatchPolicy
    return ReferencePatchPolicy(_sphinx_paths(options)["reference_patch"])


# --- SWE-bench Verified development samples --------------------------------

def _sample_paths(spec, options):
    data_dir = Path(options.get("data_dir") or REPO_ROOT / "data" / spec.instance_id)
    python = Path(options.get("python") or _venv_python(data_dir / ".venv"))
    return data_dir, python


def _build_sample(spec, options):
    from experiments.verified_samples.task import SampleTask
    data_dir, python = _sample_paths(spec, options)
    return SampleTask(spec, data_dir, python, _git_value(options))


def _preflight_sample(spec, options):
    data_dir, python = _sample_paths(spec, options)
    names = ["source.tar.gz", "task-input.json", "freeze.json"]
    if options.get("policy") == "reference":
        names.append("reference.patch")
    checks = [Check(name, (data_dir / name).is_file(), str(data_dir / name)) for name in names]
    checks.extend([Check("样例 Python 环境", python.is_file(), str(python)), _git_check(options)])
    if options.get("policy") == "llm":
        checks += _env_keys_present(require_prices=bool(options.get("budget_usd")))
    return [check.asdict() for check in checks]


def _sample_reference(task, _options):
    from experiments.sphinx_7462.oracle import ReferencePatchPolicy
    return ReferencePatchPolicy(task.reference_patch())


def _sample_entry(spec):
    return TaskEntry(
        task_id=spec.task_id,
        title=spec.title,
        toolset="repo-v2",
        default_tools=tool_names("repo-v2"),
        policies=["none", "reference", "llm"],
        build=partial(_build_sample, spec),
        preflight=partial(_preflight_sample, spec),
        notes=spec.notes,
        reference_policy=_sample_reference,
    )


# --- local repository development and holdout split ------------------------

DEFAULT_REPO_SPLIT = REPO_ROOT / "data" / PACK_NAME


def _build_split_task(spec, options):
    from experiments.repo_split.task import RepoSplitTask
    return RepoSplitTask(spec, options.get("data_dir") or DEFAULT_REPO_SPLIT,
                         _git_value(options), python=options.get("python"))


def _preflight_split(spec, options):
    checks = [_git_check(options)]
    try:
        task = _build_split_task(spec, options)
        detail = "已从冻结源码副本导入项目和 pytest"
        if options.get("workflow") == "phased" and task.spec.package == "sklearn":
            from experiments.repo_split.task import check_native_recipe
            pin = check_native_recipe(task.runtime_home, task.spec.instance_id)
            detail += f"，原生依赖符合 {pin}"
        if task.spec.native:
            detail += "。Windows 使用兼容的 wheel 构建文件，原版／参考校准待做"
        checks.append(Check("独立 Python 环境与源码导入", True, detail))
        checks.append(_python_has_pytest(task.python))
    except (OSError, ValueError, KeyError, RuntimeError) as exc:
        checks.append(Check("独立 Python 环境与源码导入", False, f"{type(exc).__name__}: {exc}"))
    else:
        try:
            task.evaluation_assets()
        except (OSError, ValueError, KeyError) as exc:
            checks.append(Check("控制端独立评测材料", False, type(exc).__name__))
        else:
            checks.append(Check("控制端独立评测材料", True, "已核对冻结材料校验值"))
    if options.get("policy") == "llm":
        checks += _env_keys_present(require_prices=bool(options.get("budget_usd")))
    return [c.asdict() for c in checks]


def _split_entry(spec):
    return TaskEntry(
        task_id=spec.task_id,
        title=spec.task_id.split("-", 1)[1],
        toolset=SPLIT_TOOLSET,
        default_tools=tool_names(SPLIT_TOOLSET),
        policies=["none", "reference", "llm"],
        build=partial(_build_split_task, spec),
        preflight=partial(_preflight_split, spec),
        notes="评测材料仅由控制端读取。留测仓库请在流程和预算固定后运行。",
        reference_policy=_sample_reference,
        group=spec.group,
        source_file_count=spec.source_file_count,
        locked_toolset=False,
    )


# --- the catalog ------------------------------------------------------------

TASKS = {
    "toy": TaskEntry(
        task_id="toy",
        title="玩具样例（timeout demo）",
        toolset="toy-v2",
        default_tools=tool_names("toy-v2"),
        policies=["scripted", "llm"],
        build=_build_toy,
        preflight=_preflight_toy,
        notes="固定夹具，免 API key 的 scripted 策略可直接跑通。",
    ),
    "sphinx-7462": TaskEntry(
        task_id="sphinx-7462",
        title="Sphinx 7462",
        toolset="repo-v2",
        default_tools=tool_names("repo-v2"),
        policies=["reference", "none", "llm"],
        build=_build_sphinx,
        preflight=_preflight_sphinx,
        notes="空 tuple 注解 Tuple[()] 触发 IndexError；需修正 annotation 的 unparse 处理。环境另需 data/sphinx-doc__sphinx-7462/ 与 py3.9 venv。",
        reference_policy=_sphinx_reference,
    ),
}


TASKS.update({spec.task_id: _sample_entry(spec) for spec in SAMPLES.values()})
TASKS.update({spec.task_id: _split_entry(spec) for spec in load_specs()})


def get_entry(task_id):
    try:
        return TASKS[task_id]
    except KeyError:
        raise ValueError(
            "Unknown task: {!r}. Available: {}".format(
                task_id, ", ".join(sorted(TASKS)))) from None
