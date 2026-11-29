"""Materialize the files that a PEP 517 build would normally generate.

``pytest`` derives its version from ``setuptools-scm`` and writes
``src/_pytest/_version.py`` during ``pip install -e .`` (see
``[tool.setuptools_scm] write_to`` in its ``pyproject.toml``).  The frozen
GitHub snapshot predates that step, so both the agent workspace and the
independent evaluation copy need the same generated module.
"""

from __future__ import annotations

from pathlib import Path


# A released version keeps ``Version(pytest.__version__)`` parseable; the
# frozen snapshot itself carries no build metadata.
PYTEST_VERSION = "7.2.0"
PYTEST_VERSION_TUPLE = (7, 2, 0)

_GENERATED = {
    "pytest": (
        "src/_pytest/_version.py",
        "# Generated for the sample workspace; mirrors setuptools-scm output.\n"
        f'__version__ = version = "{PYTEST_VERSION}"\n'
        f"__version_tuple__ = version_tuple = {PYTEST_VERSION_TUPLE!r}\n",
    ),
}


def materialize(workspace, package):
    """Create build-generated modules under *workspace*; return created paths."""
    entry = _GENERATED.get(package)
    if entry is None:
        return []
    relative, content = entry
    target = Path(workspace) / relative
    if target.exists():
        return []
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return [relative]
