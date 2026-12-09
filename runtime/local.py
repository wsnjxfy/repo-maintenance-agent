"""Local-machine Environment: filesystem, git and subprocess primitives.

Path safety (traversal, symlinks/reparse points, Windows reserved names) and
visibility (readable/editable/protected) are guaranteed here; handlers never
re-implement either rule.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from contracts.visibility import Visibility
from runtime import fsguard, process


class LocalEnvironment:
    def __init__(self, workspace, *, python=None, git="git", protected_paths=(),
                 visibility=None, scratch=None, source_dir=None, isolate_visible_tests=False):
        self.workspace = Path(workspace).resolve()
        if not self.workspace.is_dir():
            raise ValueError("Workspace must be an existing directory")
        self.source_dir = (None if source_dir is None else
                           fsguard.safe_path(self.workspace, source_dir, allow_dot=True))
        self.python = str(python) if python else sys.executable
        self.git = str(git) if git else "git"
        self.protected_paths = tuple(protected_paths)
        if visibility is None:
            visibility = Visibility(protected=tuple(protected_paths))
        self.visibility = visibility
        self.scratch = Path(scratch) if scratch else self.workspace.parent / ".scratch"
        self.isolate_visible_tests = isolate_visible_tests
        if isolate_visible_tests and self.scratch.resolve().is_relative_to(self.workspace):
            raise ValueError("Visible test scratch must be outside the workspace")
        self.scratch.mkdir(parents=True, exist_ok=True)
        self._counter = 0

    # --- boundaries --------------------------------------------------------
    def resolve(self, path, allow_dot=False):
        return fsguard.safe_path(self.workspace, path, allow_dot=allow_dot)

    def is_readable(self, path):
        return self.visibility.allows_read(path)

    def is_editable(self, path):
        return self.visibility.allows_edit(path)

    def is_protected(self, name):
        return not self.visibility.allows_edit(name)

    def require_readable(self, path):
        if not self.is_readable(path):
            raise PermissionError("Path is outside the readable set: " + path)

    def require_editable(self, path):
        if not self.is_editable(path):
            raise PermissionError("Path is read-only or outside the editable set: " + path)

    # --- text/bytes --------------------------------------------------------
    def read_bytes(self, path):
        self.require_readable(path)
        return self.resolve(path).read_bytes()

    def write_bytes(self, path, data):
        self.require_editable(path)
        target = self.resolve(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def read_text(self, path):
        return self.read_bytes(path).decode("utf-8")

    def write_text(self, path, content):
        self.write_bytes(path, content.encode("utf-8"))

    def exists(self, path):
        if not self.is_readable(path):
            return False
        return self.resolve(path, allow_dot=True).exists()

    def is_file(self, path):
        if not self.is_readable(path):
            return False
        return self.resolve(path, allow_dot=True).is_file()

    def delete(self, path):
        self.require_editable(path)
        self.resolve(path).unlink()

    def list_files(self, subdir="."):
        target = self.resolve(subdir, allow_dot=True)
        prefix = "" if target == self.workspace else target.relative_to(self.workspace).as_posix() + "/"
        names = [name for name in fsguard.files(self.workspace) if name.startswith(prefix)]
        if target.is_file():
            names = [target.relative_to(self.workspace).as_posix()]
        return sorted(self.visibility.filter(names))

    def manifest(self):
        return {name: digest for name, digest in fsguard.files(self.workspace).items()
                if self.is_readable(name)}

    # --- execution ---------------------------------------------------------
    def for_visible_tests(self, deadline):
        if self.isolate_visible_tests:
            return _DisposableVisibleTests(self, deadline)
        return self

    def run(self, command, cwd=".", timeout=60, stdin=None, env_extra=None, logs=None):
        environment = process.worker_env(self.workspace, self.python, self.source_dir)
        temp_dir = self.scratch / "tmp"
        temp_dir.mkdir(parents=True, exist_ok=True)
        environment.update({name: str(temp_dir) for name in (
            "TEMP", "TMP", "HOME", "USERPROFILE", "MPLCONFIGDIR", "XDG_CACHE_HOME")})
        environment.update(env_extra or {})
        cwd_path = self.workspace if cwd in ("", ".") else self.resolve(cwd, allow_dot=True)
        if stdin is not None:
            try:
                completed = subprocess.run(command, cwd=str(cwd_path), env=environment, input=stdin,
                                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
            except subprocess.TimeoutExpired:
                return {"returncode": None, "stdout": "", "stderr": "Command exceeded its timeout",
                        "timed_out": True}
            return {"returncode": completed.returncode,
                    "stdout": completed.stdout.decode("utf-8", errors="replace"),
                    "stderr": completed.stderr.decode("utf-8", errors="replace"),
                    "timed_out": False}
        if logs is None:
            self._counter += 1
            logs = (self.scratch / ("run-%04d.stdout.log" % self._counter),
                    self.scratch / ("run-%04d.stderr.log" % self._counter))
        out_log, err_log = (Path(item) for item in logs)
        out_log.parent.mkdir(parents=True, exist_ok=True)
        result = process.process(command, cwd_path, environment, out_log, err_log, timeout)
        result["stdout"] = out_log.read_text(encoding="utf-8", errors="replace")
        result["stderr"] = err_log.read_text(encoding="utf-8", errors="replace")
        return result

    def export_patch(self, destination, baseline=None):
        """Export the full workspace diff against the initial commit."""
        environment = process.worker_env(self.workspace, self.python)
        add = subprocess.run([self.git, "add", "-A"], cwd=str(self.workspace), env=environment,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if add.returncode:
            raise ValueError("git add failed: " + add.stderr.decode("utf-8", errors="replace"))
        diff = subprocess.run([self.git, "diff", "--cached", "--binary", "--full-index", "HEAD"],
                              cwd=str(self.workspace), env=environment,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if diff.returncode:
            raise ValueError("git diff failed: " + diff.stderr.decode("utf-8", errors="replace"))
        Path(destination).write_bytes(diff.stdout)


class _DisposableVisibleTests:
    """Validate targets in the Agent workspace and run tests on a fresh copy."""

    def __init__(self, env, deadline):
        self.env = env
        self.deadline = deadline

    @staticmethod
    def _excluded(name):
        name = name.casefold()
        return (name in fsguard.IGNORED_DIRS or name in {"control-only", ".coverage"}
                or name.startswith(".env") or name.endswith((".pyc", ".pyo")))

    def is_readable(self, path):
        if not isinstance(path, str) or not self.env.is_readable(path):
            return False
        try:
            relative = self.env.resolve(path, allow_dot=True).relative_to(self.env.workspace)
        except (ValueError, OSError):
            return False
        return (self.env.is_readable(relative.as_posix())
                and not any(self._excluded(part) for part in relative.parts))

    def exists(self, path):
        return self.is_readable(path) and self.env.exists(path)

    def is_file(self, path):
        return self.is_readable(path) and self.env.is_file(path)

    def list_files(self, subdir="."):
        return [name for name in self.env.list_files(subdir)
                if not any(self._excluded(part) for part in name.split("/"))]

    def _copy(self, destination, deadline):
        root = self.env.workspace
        destination.mkdir()

        def raise_walk_error(error):
            raise error

        for directory, dirs, files in os.walk(root, followlinks=False, onerror=raise_walk_error):
            source = Path(directory)
            relative = source.relative_to(root)
            target_dir = destination / relative
            dirs[:] = sorted(name for name in dirs if not self._excluded(name))
            for name in dirs:
                process.time_left(deadline)
                if fsguard.is_link(source / name):
                    raise ValueError("Workspace contains a link or reparse point")
            if self.env.is_readable(relative.as_posix()):
                target_dir.mkdir(parents=True, exist_ok=True)
            for name in sorted(files):
                process.time_left(deadline)
                if self._excluded(name) or not self.env.is_readable((relative / name).as_posix()):
                    continue
                original = source / name
                if fsguard.is_link(original) or not original.is_file():
                    raise ValueError("Visible test copy requires regular workspace files")
                target_dir.mkdir(parents=True, exist_ok=True)
                target = target_dir / name
                with original.open("rb") as reader, target.open("xb") as writer:
                    while chunk := reader.read(1024 * 1024):
                        process.time_left(deadline)
                        writer.write(chunk)
                shutil.copymode(original, target, follow_symlinks=False)

    def run(self, command, *, timeout=60, logs=None):
        started = time.monotonic()
        deadline = started + float(timeout)
        if self.deadline is not None:
            deadline = min(deadline, self.deadline)
        scratch = self.env.scratch.resolve(strict=True)
        process_timeout = None
        try:
            process.time_left(deadline)
            with tempfile.TemporaryDirectory(prefix="vt-", dir=scratch) as directory:
                disposable = Path(directory).resolve(strict=True)
                if disposable.parent != scratch or disposable.is_relative_to(self.env.workspace):
                    raise ValueError("Unsafe visible test copy directory")
                source_dir = self.env.source_dir
                source = source_dir.relative_to(self.env.workspace).as_posix() if source_dir else None
                copy = disposable / "w"
                self._copy(copy, deadline)
                isolated_env = LocalEnvironment(copy, python=self.env.python, git=self.env.git,
                                                visibility=self.env.visibility, scratch=disposable / "s",
                                                source_dir=source)
                process_timeout = process.time_left(deadline)
                result = isolated_env.run(command, timeout=process_timeout, logs=logs)
        except TimeoutError:
            message = "Visible test budget expired before starting pytest"
            if logs is not None:
                stdout, stderr = map(Path, logs)
                stdout.write_bytes(b"")
                stderr.write_text(message + "\n", encoding="utf-8")
            result = {"returncode": None, "stdout": "", "stderr": message,
                      "timed_out": True, "cleanup": None}
        result.update(
            isolation="disposable_workspace",
            test_process_timeout_seconds=process_timeout,
            elapsed_seconds=round(time.monotonic() - started, 4),
        )
        return result
