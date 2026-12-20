"""Derive neighboring and nested examples from the public recursive lint command."""
import json
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("kind", ["sibling", "nested", "package", "file"])
def test_generated(tmp_path, kind):
    src = tmp_path / "src"
    src.mkdir()
    generated = src / "gen"
    generated.mkdir()
    if kind == "package":
        (generated / "__init__.py").touch()
    ignored = generated / ("nested" if kind == "nested" else "") / "skip.py"
    kept = src / ("gen2" if kind == "sibling" else "") / "keep.py"
    pattern = "^src/gen/.*$"
    if kind == "file":
        ignored = src / "skip.py"
        pattern = "^src/skip[.]py$"
    for file in (kept, ignored):
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("print(undefined_public_example)\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text(
        '[tool.pylint.MASTER]\nignore-paths = ["' + pattern + '"]\n', encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "-B", "-m", "pylint", "--rcfile=pyproject.toml", "--recursive=y",
         "--jobs=1", "--disable=all", "--enable=undefined-variable", "--persistent=n",
         "--score=n", "--reports=n", "--output-format=json", "./src/"],
        cwd=tmp_path, capture_output=True, encoding="utf-8", timeout=20)
    assert proc.returncode == 2, (proc.stdout, proc.stderr)
    reported = [Path(item["path"]).name for item in json.loads(proc.stdout)]
    assert reported == ["keep.py"], reported
