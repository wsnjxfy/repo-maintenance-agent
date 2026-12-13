"""Public repro for the recursive ignore-paths report in Pylint 7080."""

import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("target", ["src/", "./src/"])
def test_recursive_ignore_from_project_root(tmp_path, target):
    src = tmp_path / "src"
    generated = src / "gen"
    generated.mkdir(parents=True)
    (generated / "ignored.py").write_text("print(unknown_generated_name)\n", encoding="utf-8")
    (src / "kept.py").write_text("print(unknown_kept_name)\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pylint.MASTER]\nignore-paths = ["^src/gen/.*$"]\n', encoding="utf-8"
    )

    result = subprocess.run(
        [sys.executable, "-B", "-m", "pylint", "--rcfile=pyproject.toml", "--recursive=y",
         "--jobs=1", "--disable=all", "--enable=undefined-variable", "--persistent=n", "--score=n",
         "--reports=n", "--output-format=json", target],
        cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=12,
    )
    assert result.returncode == 2, (result.stdout, result.stderr)
    diagnostics = json.loads(result.stdout)
    reported = [Path(item["path"]).name for item in diagnostics]
    assert reported == ["kept.py"], f"Recursive lint reported {reported}; expected only kept.py"

