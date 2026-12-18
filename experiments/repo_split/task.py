"""Unified task adapter. Evaluation assets are never copied into the agent workspace."""

from __future__ import annotations

import json
from pathlib import Path

from contracts.visibility import Visibility
from experiments.repo_split.probes import public_probe, public_seed
from experiments.repo_split.runtime import apply_runtime_files, prepared_archive, runtime_python, verify_proof
from experiments.repo_split.specs import TOOLSET
from experiments.sphinx_7462.prepare import digest, extract_source, prepare_workspace
from experiments.verified_samples.task import SampleTask
from runtime.fsguard import write_json


_PYLINT_PUBLIC_TEST = "tests/test_hj10_public_recursive_ignore.py"
_SPHINX_PUBLIC_TEST = "tests/test_hj10_sphinx_10673.py"


def _install_fixture(workspace, name, destination, *, seed=None):
    fixture = Path(__file__).with_name("fixtures") / name
    with (workspace / destination).open("xb") as output:
        if seed is not None:
            if not isinstance(seed, tuple) or not 1 <= len(seed) <= 4 or not all(
                    type(n) is int and 0 <= n < 1000 for n in seed):
                raise ValueError("Invalid public generator seed")
            output.write(f"PUBLIC_SEED = {seed!r}\n".encode("ascii"))
        output.write(fixture.read_bytes())
    with (workspace / ".git" / "info" / "exclude").open("a", encoding="utf-8") as rules:
        rules.write(f"\n/{destination}\n")


def check_native_recipe(home, instance):
    """Reject stale wheel layouts before opening a phased model session."""
    from importlib.metadata import distributions

    recipe = json.loads(Path(__file__).with_name("runtime-recipes.json").read_bytes())[instance]
    pin, = (item for item in recipe["requirements"] if item.startswith("scikit-learn=="))
    sites = list((home / ".venv").glob("lib*/python*/site-packages"))
    sites.append(home / ".venv/Lib/site-packages")
    installed = [dist.version for dist in distributions(path=[str(p) for p in sites if p.is_dir()])
                 if dist.metadata.get("Name", "").lower().replace("_", "-") == "scikit-learn"]
    if installed != [pin.split("==")[1]]:
        raise ValueError(f"Uncalibrated native runtime {installed}. Select a verified pack with {pin}.")
    return pin


class RepoSplitTask(SampleTask):
    toolset = TOOLSET

    def __init__(self, spec, pack, git, python=None):
        pack = Path(pack).resolve()
        self.runtime_home = pack / "runtime" / spec.instance_id
        self.control_dir = pack / "control-only" / spec.group / spec.instance_id
        super().__init__(spec, pack / spec.group / spec.instance_id, python or runtime_python(self.runtime_home), git)
        self.protocol["evaluation_timeout_seconds"] = 300
        if spec.instance_id == "sphinx-doc__sphinx-10673":
            self.protocol.update(prioritize_visible_tests=True, baseline_probe=True,
                                 visible_test_targets=(_SPHINX_PUBLIC_TEST + "::test_toctree_generated_pages",))
        if spec.instance_id in {"django__django-12155", "scikit-learn__scikit-learn-25102"}:
            self.protocol["calibrate_public_runtime"] = True
        if spec.instance_id == "psf__requests-2931":
            self.protocol["prioritize_visible_tests"] = True
            # Public test from the original repository, scoped to the affected URL code.
            self.protocol["visible_test_targets"] = (
                "test_requests.py::TestRequests::test_params_bytes_are_encoded",
            )
        if spec.instance_id == "pylint-dev__pylint-7080":
            self.protocol["isolate_visible_tests"] = True
            self.protocol["prioritize_visible_tests"] = True
            self.protocol["visible_test_targets"] = (
                _PYLINT_PUBLIC_TEST + "::test_recursive_ignore_from_project_root",
            )
        self._runtime = verify_proof(self.runtime_home, self.python, self.check_archive(), spec)
        self._source_archive = prepared_archive(self.runtime_home, self.archive, self._runtime)
        self.source_dir = spec.source_dir
        self.runtime_artifacts = tuple(self._runtime["artifacts"])
        self.visibility = Visibility(protected=self.runtime_artifacts)

    def extract_archive(self, workspace):
        self.check_archive()
        extract_source(self._source_archive, workspace)

    def prepare_runtime(self, workspace):
        workspace = Path(workspace)
        apply_runtime_files(workspace, self.runtime_home, self._runtime)
        if self.spec.package == "matplotlib" and (workspace / ".git").is_dir():
            # The extracted snapshot has no upstream Git history for setuptools-scm.
            (workspace / ".git" / "shallow").touch(exist_ok=True)

    def prepare(self, run_dir):
        run_dir = Path(run_dir)
        workspace = run_dir / "workspace"
        self.check_archive()
        expected = self._runtime["derived_archive_sha256"] or self._runtime["source_sha256"]
        prepare_workspace(self._source_archive, workspace, run_dir / "baseline", self.python, self.git,
                          expected_sha256=expected, skip_env_probe=True)
        if self.runtime_artifacts:
            self.prepare_runtime(workspace)
            # Generated files belong to this runtime, outside the source patch.
            exclude = workspace / ".git" / "info" / "exclude"
            exclude.parent.mkdir(parents=True, exist_ok=True)
            with exclude.open("a", encoding="utf-8") as rules:
                rules.write("\n")
                rules.writelines(f"/{path}\n" for path in self.runtime_artifacts)
        write_json(run_dir / "task-input.json", self.task_input)
        return workspace

    def prepare_behavior_probe(self, workspace, protocol):
        if self.spec.group != "dev":
            return
        flags = protocol.get("phased_features") or {}
        expanded = protocol.get("max_actions", 0) >= 120 and flags.get("iterative_repair", True)
        if expanded and self.spec.instance_id == "psf__requests-2931":
            primary = "test_hj10_binary_body.py"
            extra = "test_hj10_binary_variants.py"
            if any(self.visibility.allows_edit(p) or not self.visibility.allows_read(p)
                   for p in (primary, extra)):
                raise ValueError("Public probes must be readable and protected")
            regression = tuple(protocol["visible_test_targets"])
            _install_fixture(workspace, "binary_body.py", primary)
            target = primary + "::test_binary_put"
            protocol.update(baseline_probe=True, prioritize_visible_tests=True,
                            behavior_target=target, visible_test_targets=(target,),
                            regression_targets=regression)
            if flags.get("generated_cases", True):
                _install_fixture(workspace, "binary_variants.py", extra)
                protocol["variant_target"] = extra + "::test_generated"
            return
        if self.spec.instance_id == "pylint-dev__pylint-7080":
            protocol.update(baseline_probe=True, behavior_target=protocol["visible_test_targets"][0],
                            regression_targets=("tests/lint/unittest_lint.py::test_recursive_ignore",))
            if expanded and flags.get("generated_cases", True):
                extra = "tests/test_hj10_recursive_variants.py"
                if self.visibility.allows_edit(extra) or not self.visibility.allows_read(extra):
                    raise ValueError("Public probes must be readable and protected")
                _install_fixture(workspace, "recursive_variants.py", extra)
                protocol["variant_target"] = extra + "::test_generated"
            return
        probe = public_probe(self.problem)
        if not probe:
            return
        destination = probe.target.partition("::")[0]
        if (self.visibility.allows_edit(destination) or not self.visibility.allows_read(destination)
                or not (workspace / destination).parent.is_dir()):
            raise ValueError("Public probe must be installed in a protected test directory")
        _install_fixture(workspace, probe.fixture, destination)
        protocol.update(baseline_probe=True, prioritize_visible_tests=True,
                        visible_test_targets=(probe.target,), behavior_target=probe.target,
                        regression_targets=probe.regression)
        if (protocol.get("phased_features") or {}).get("generated_cases", True):
            seed = public_seed(probe, self.problem)
            if seed:
                extra = Path(destination).with_name("test_hj10_variants.py").as_posix()
                if self.visibility.allows_edit(extra) or not self.visibility.allows_read(extra):
                    raise ValueError("Generated examples must be protected and readable")
                _install_fixture(workspace, probe.generator, extra, seed=seed)
                protocol["variant_target"] = extra + "::test_generated"

    def prepare_visible_tests(self, workspace):
        instance = self.spec.instance_id
        if instance == "pylint-dev__pylint-7080":
            name, destination = "pylint_recursive_ignore.py", _PYLINT_PUBLIC_TEST
        elif instance == "sphinx-doc__sphinx-10673":
            name, destination = "sphinx_toctree.py", _SPHINX_PUBLIC_TEST
        elif not self.protocol.get("calibrate_public_runtime"):
            return
        elif instance == "django__django-12155":
            name, destination = "django_public_setup.py", "tests/admin_docs/conftest.py"
        elif instance == "scikit-learn__scikit-learn-25102":
            check_native_recipe(self.runtime_home, instance)
            return
        else:
            return
        _install_fixture(workspace, name, destination)

    def evaluation_assets(self):
        record = json.loads((self.control_dir / "evaluation.json").read_text(encoding="utf-8"))
        self._check_identity(record)
        for label, count in (("FAIL_TO_PASS", self.spec.f2p_count), ("PASS_TO_PASS", self.spec.p2p_count)):
            if not isinstance(record[label], list) or len(record[label]) != count or len(set(record[label])) != count:
                raise ValueError("The control-side test labels changed")
        if set(record["FAIL_TO_PASS"]) & set(record["PASS_TO_PASS"]):
            raise ValueError("Requirement and regression labels overlap")
        for name in ("reference.patch", "test.patch"):
            file = self.control_dir / name
            metadata = record["files"][name]
            if file.stat().st_size != metadata["bytes"] or digest(file) != metadata["sha256"]:
                raise ValueError("A control-side evaluation patch changed")
        return record

    def reference_patch(self, path=None):
        if path is not None:
            raise ValueError("The repository split accepts the frozen reference patch only")
        self.evaluation_assets()
        return self.control_dir / "reference.patch"

    def evaluate(self, run_dir, workspace, patch):
        from .evaluate import evaluate_repo_split
        return evaluate_repo_split(self, Path(run_dir) / "evaluation", patch)
