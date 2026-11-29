"""Create the dedicated uv environments for the 12 repo_split tasks.

This is the environment-only stage.  For every selected task it writes the
pinned requirement set from ``runtime-recipes.json`` and runs::

    uv venv --no-python-downloads --python <recipe> runtime/<instance>/.venv
    uv pip install --python <venv python> -r runtime/<instance>/requirements.txt

It does not download sources, run tests, or probe imports.  Prepare the data
first and probe afterwards with the existing commands::

    python -B -m experiments.repo_split.prepare --task dev-flask-5014
    python -B -m experiments.repo_split.runtime --task dev-flask-5014 --probe-only

Usage (from the repository root)::

    python -B -m scripts.setup_repo_split_envs --dry-run
    python -B -m scripts.setup_repo_split_envs
    python -B -m scripts.setup_repo_split_envs --only dev
    python -B -m scripts.setup_repo_split_envs --task dev-flask-5014 --task test-astropy-13033

The script is idempotent: an existing matching environment is reused and the
pinned requirements are re-applied.  ``--recreate`` removes and rebuilds the
environment when the interpreter version no longer matches the recipe.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from experiments.repo_split.runtime import runtime_python
from experiments.repo_split.specs import PACK_NAME, load_specs

RECIPES_PATH = ROOT / "experiments" / "repo_split" / "runtime-recipes.json"


def _uv():
    path = shutil.which("uv")
    if path is None:
        raise SystemExit("uv was not found on PATH; install uv 0.9+ and retry")
    return path


def _environment():
    env = os.environ.copy()
    # Copying avoids hardlink failures on Windows when the cache and the
    # target environment live on different volumes or under a filter driver.
    env.setdefault("UV_LINK_MODE", "copy")
    env["PYTHONUTF8"] = "1"
    return env


def _run(command, *, dry_run, env, timeout):
    print("+ " + " ".join(str(part) for part in command), flush=True)
    if dry_run:
        return
    subprocess.run(command, check=True, env=env, timeout=timeout)


def _python_version(python, *, env, timeout):
    completed = subprocess.run(
        [str(python), "-B", "-c",
         "import sys; print('{}.{}'.format(*sys.version_info[:2]))"],
        capture_output=True, encoding="utf-8", errors="replace",
        env=env, timeout=timeout,
    )
    if completed.returncode:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"Could not inspect {python}: {detail[-800:]}")
    return completed.stdout.strip()


def _remove_environment(home):
    venv = home / ".venv"
    if not venv.exists():
        return
    # Guard against a wrong --pack-dir value before deleting anything.
    if venv.name != ".venv" or venv.is_symlink() or venv.parent != home:
        raise RuntimeError("Refusing to remove an unexpected path: " + str(venv))
    shutil.rmtree(venv)


def _prepare_one(spec, recipe, *, pack, uv, env, args):
    home = pack / "runtime" / spec.instance_id
    python = runtime_python(home)
    requirements = home / "requirements.txt"
    wanted = recipe["python"]
    pins = "\n".join(recipe["requirements"]) + "\n"
    print(f"\n=== {spec.task_id} | {spec.instance_id} | Python {wanted} | {len(recipe['requirements'])} pins ===")

    if args.dry_run:
        print(f"[dry-run] would write {requirements}")
        if args.recreate:
            print(f"[dry-run] would remove {home / '.venv'}")
        print(f"[dry-run] would run: {uv} venv --no-python-downloads "
              f"--python {args.python or wanted} {home / '.venv'}")
        print(f"[dry-run] would run: {uv} pip install --python {python} -r {requirements}")
        return {"task": spec.task_id, "instance_id": spec.instance_id, "group": spec.group,
                "python": wanted, "requirements": len(recipe["requirements"]),
                "environment": str(home / ".venv"), "requirements_file": str(requirements),
                "status": "dry-run"}

    home.mkdir(parents=True, exist_ok=True)
    requirements.write_text(pins, encoding="utf-8")

    if args.recreate:
        print(f"[recreate] removing {home / '.venv'}")
        _remove_environment(home)

    if python.is_file():
        installed = _python_version(python, env=env, timeout=args.timeout)
        if installed != wanted:
            raise RuntimeError(
                f"{python} is Python {installed}, recipe needs {wanted}; pass --recreate")
        print(f"[venv] reuse existing Python {installed}: {python}")
    else:
        venv = home / ".venv"
        command = [uv, "venv", "--no-python-downloads",
                   "--python", args.python or wanted, str(venv)]
        if venv.exists():
            # A partial or foreign environment: let uv clear it explicitly.
            command.insert(2, "--clear")
        _run(command, dry_run=False, env=env, timeout=args.timeout)
        installed = _python_version(python, env=env, timeout=args.timeout)
        if installed != wanted:
            raise RuntimeError(
                f"created Python {installed}, recipe needs {wanted}; check --python")

    _run([uv, "pip", "install", "--python", str(python), "-r", str(requirements)],
         dry_run=False, env=env, timeout=args.timeout)
    return {"task": spec.task_id, "instance_id": spec.instance_id, "group": spec.group,
            "python": wanted, "requirements": len(recipe["requirements"]),
            "environment": str(home / ".venv"), "requirements_file": str(requirements),
            "status": "ok"}


def main(argv=None):
    specs = load_specs()
    by_task = {spec.task_id: spec for spec in specs}
    recipes = json.loads(RECIPES_PATH.read_text(encoding="utf-8"))
    if set(recipes) != {spec.instance_id for spec in specs}:
        raise SystemExit("runtime-recipes.json does not cover exactly the repo_split roster")

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("--pack-dir", type=Path, default=ROOT / "data" / PACK_NAME,
                        help=f"Local pack directory (default: data/{PACK_NAME})")
    parser.add_argument("--task", action="append", choices=sorted(by_task),
                        help="Task id; repeat for more than one")
    parser.add_argument("--only", choices=("dev", "test", "all"), default="all",
                        help="Select a group when --task is omitted")
    parser.add_argument("--python", help="uv interpreter selector or path "
                                         "(default: the recipe's pinned Python)")
    parser.add_argument("--recreate", action="store_true",
                        help="Remove and rebuild each selected environment")
    parser.add_argument("--dry-run", action="store_true",
                        help="Print the planned commands without touching the filesystem")
    parser.add_argument("--timeout", type=int, default=1800,
                        help="Timeout in seconds for each uv command (default: 1800)")
    args = parser.parse_args(argv)
    if args.timeout < 1:
        parser.error("--timeout must be positive")

    selected = [spec for spec in specs
                if (not args.task or spec.task_id in args.task)
                and (args.only == "all" or spec.group == args.only)]
    if not selected:
        parser.error("no tasks selected")

    pack = args.pack_dir.resolve()
    uv = _uv()
    env = _environment()
    results = []
    failures = []
    for spec in selected:
        try:
            results.append(_prepare_one(spec, recipes[spec.instance_id],
                                        pack=pack, uv=uv, env=env, args=args))
        except (OSError, RuntimeError, subprocess.SubprocessError, KeyError) as exc:
            failures.append((spec.task_id, f"{type(exc).__name__}: {exc}"))
            print(f"[fail] {spec.task_id}: {exc}", file=sys.stderr)
        else:
            print(f"[ok] {spec.task_id}")

    summary = {
        "pack": str(pack),
        "python_override": args.python,
        "dry_run": args.dry_run,
        "tasks": results,
        "failures": [{"task": task, "error": error} for task, error in failures],
    }
    if not args.dry_run:
        summary_path = pack / "runtime" / "setup-summary.json"
        summary_path.parent.mkdir(parents=True, exist_ok=True)
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")
        print(f"\nsummary: {summary_path}")
    print(f"\ndone: {len(results)} ok, {len(failures)} failed")
    for task, error in failures:
        print(f"  - {task}: {error}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
