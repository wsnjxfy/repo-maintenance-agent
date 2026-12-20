"""Trusted runtime settings for the local SWE-bench Verified split."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import json
from pathlib import Path
import re


# Reuse the original local directory and its already prepared bundles.
PACK_NAME = "repo-split-15-20261128"
# Split tasks use repo-v2 (the frozen hxy comparison configuration). The
# experimental repo-v3 toolset (run_scratch_tests) is disabled; repo-edit
# stays available as an optional no-host-code-execution toolset.

TOOLSET = "repo-v2"


@dataclass(frozen=True)
class RepoSpec:
    task_id: str
    instance_id: str
    group: str
    repo: str
    base_commit: str
    source_dir: str
    package: str
    f2p_count: int
    p2p_count: int
    source_file_count: int
    native: bool = False


# Prefix IDs to preserve the existing four Web entries, including Flask 5014.
_RUNTIME = {
    "pallets__flask-5014": ("flask-5014", "src", "flask"),
    "psf__requests-2931": ("requests-2931", ".", "requests"),
    "pytest-dev__pytest-5631": ("pytest-5631", "src", "pytest"),
    "pylint-dev__pylint-7080": ("pylint-7080", ".", "pylint"),
    "sphinx-doc__sphinx-10673": ("sphinx-10673", ".", "sphinx"),
    "sympy__sympy-20438": ("sympy-20438", ".", "sympy"),
    "django__django-12155": ("django-12155", ".", "django"),
    "scikit-learn__scikit-learn-25102": ("scikit-learn-25102", ".", "sklearn"),
    "astropy__astropy-13033": ("astropy-13033", ".", "astropy"),
    "matplotlib__matplotlib-20859": ("matplotlib-20859", "lib", "matplotlib"),
    "pydata__xarray-6938": ("xarray-6938", ".", "xarray"),
    "mwaskom__seaborn-3187": ("seaborn-3187", ".", "seaborn"),
}
_NATIVE = {"astropy", "matplotlib", "sklearn"}


def load_catalog():
    return json.loads(Path(__file__).with_name("catalog.json").read_text(encoding="utf-8"))


def load_specs():
    rows = load_catalog()["instances"]
    if len(rows) != len(_RUNTIME) or {row["instance_id"] for row in rows} != set(_RUNTIME):
        raise ValueError("The local repository split roster is incomplete")
    if Counter(row["split"] for row in rows) != {"dev": 8, "test": 4}:
        raise ValueError("The local split must contain 8 development and 4 test repos")
    if len({row["repo"].casefold() for row in rows}) != len(rows):
        raise ValueError("The local split repeats a repository")
    specs = []
    for row in rows:
        short, source_dir, package = _RUNTIME[row["instance_id"]]
        if not re.fullmatch(r"[0-9a-f]{40}", row["base_commit"]):
            raise ValueError("The local split requires pinned Git commits")
        source_file_count = row["source_file_count"]
        if type(source_file_count) is not int or source_file_count < 1:
            raise ValueError(f"Invalid source_file_count for {row['instance_id']}")
        specs.append(RepoSpec(f"{row['split']}-{short}", row["instance_id"], row["split"],
                              row["repo"], row["base_commit"], source_dir, package,
                              row["f2p_count"], row["p2p_count"], source_file_count,
                              native=package in _NATIVE))
    return specs
