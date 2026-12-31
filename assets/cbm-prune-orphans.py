#!/usr/bin/env python3
"""Delete codebase-memory-mcp indexes whose repository root no longer exists.

Repo-only helper. It is never applied to a chezmoi target and is never
templated. The run_after_zz-prune-codebase-memory-mcp shell and PowerShell
hooks run it with --apply on macOS, Linux, WSL2, and native Windows applies.

A project is deleted only when its root path is absent and either the root's
parent directory exists and is not empty, or the nearest existing ancestor
lies inside a Git working tree (it or one of its ancestors has a .git entry).
An unmounted volume leaves either no parent or an empty mount-point directory
outside any checkout, so indexes on a missing NFS share or external disk are
kept. A root that cannot be checked is kept. Roots passed with --keep are
never deleted.

Usage:
  cbm-prune-orphans.py [--apply] [--cbm PATH] [--keep PATH]...

Without --apply the helper only reports what it would delete.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

PAGE_SIZE = 500
SESSION_PROBE = "codebase-memory"
CLI_TIMEOUT_SECONDS = 180
VERSION_TIMEOUT_SECONDS = 10
LOOKUP_TIMEOUT_SECONDS = 30


class CbmError(Exception):
    pass


@dataclass(frozen=True)
class Project:
    name: str
    root: str


def is_wsl() -> bool:
    return bool(os.environ.get("WSL_DISTRO_NAME")) or "microsoft" in platform.release().lower()


def is_windows_path(value: str) -> bool:
    if value.lower().endswith(".exe"):
        return True
    parts = Path(value).parts
    return len(parts) > 2 and parts[1] == "mnt" and len(parts[2]) == 1 and parts[2].isalpha()


def is_native_candidate(candidate: str | None, wsl: bool) -> bool:
    if not candidate:
        return False
    path = Path(candidate)
    if not path.is_file() or not os.access(path, os.X_OK):
        return False
    if not wsl:
        return True
    return not any(is_windows_path(value) for value in (candidate, os.path.realpath(candidate)))


def resolve_cbm() -> str | None:
    if sys.platform == "win32":
        managed = str(Path.home() / ".local" / "codebase-memory-mcp.exe")
        if is_native_candidate(managed, False):
            return managed
        found = shutil.which("codebase-memory-mcp.exe")
        return found if is_native_candidate(found, False) else None
    wsl = is_wsl()
    mise = shutil.which("mise")
    if is_native_candidate(mise, wsl):
        try:
            found = subprocess.run(
                [mise, "which", "codebase-memory-mcp"],
                capture_output=True,
                text=True,
                check=False,
                timeout=LOOKUP_TIMEOUT_SECONDS,
            ).stdout.strip()
        except (OSError, subprocess.TimeoutExpired):
            found = ""
        if is_native_candidate(found, wsl):
            return found
    found = shutil.which("codebase-memory-mcp")
    return found if is_native_candidate(found, wsl) else None


def run_tool(cbm: str, tool: str, *args: str) -> dict:
    try:
        result = subprocess.run(
            [cbm, "cli", "--json", tool, *args],
            capture_output=True,
            text=True,
            check=False,
            timeout=CLI_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as error:
        raise CbmError(
            f"codebase-memory-mcp cli {tool} did not finish within {CLI_TIMEOUT_SECONDS} seconds"
        ) from error
    except OSError as error:
        raise CbmError(f"codebase-memory-mcp cli {tool} could not start: {error}") from error
    try:
        envelope = json.loads(result.stdout)
    except json.JSONDecodeError:
        envelope = None
    if result.returncode != 0 or not isinstance(envelope, dict) or envelope.get("isError"):
        detail = " ".join(
            part.strip() for part in (result.stdout, result.stderr) if part.strip()
        )
        raise CbmError(f"codebase-memory-mcp cli {tool} failed: {detail or f'exit {result.returncode}'}")
    content = envelope.get("structuredContent")
    if not isinstance(content, dict):
        raise CbmError(f"codebase-memory-mcp cli {tool} returned no structured content")
    return content


def list_projects(cbm: str) -> list[Project]:
    projects: list[Project] = []
    offset = 0
    while True:
        page = run_tool(
            cbm, "list_projects", "--format", "json",
            "--limit", str(PAGE_SIZE), "--offset", str(offset),
        )
        for entry in page.get("projects", []):
            if not isinstance(entry, dict):
                continue
            name = entry.get("name")
            root = entry.get("root_path")
            if isinstance(name, str) and name:
                projects.append(Project(name, root if isinstance(root, str) else ""))
        next_offset = page.get("next_offset")
        if not page.get("has_more") or not isinstance(next_offset, int) or next_offset <= offset:
            return projects
        offset = next_offset


def normalize(path: str) -> str:
    return os.path.normcase(os.path.realpath(path))


@dataclass(frozen=True)
class Verdict:
    delete: bool
    reason: str
    report: bool = False


def inside_git_worktree(path: str) -> bool | None:
    drive = os.path.splitdrive(path)[0]
    if drive:
        # An offline share raises ENOENT at every level; probe it once, not once per component.
        try:
            os.lstat(drive + os.sep)
        except FileNotFoundError:
            return False
        except OSError:
            return None
    current = path
    while True:
        try:
            os.lstat(current)
            break
        except FileNotFoundError:
            pass
        except OSError:
            return None
        ancestor = os.path.dirname(current)
        if ancestor == current:
            return False
        current = ancestor
    while True:
        try:
            os.lstat(os.path.join(current, ".git"))
            return True
        except FileNotFoundError:
            pass
        except OSError:
            return None
        ancestor = os.path.dirname(current)
        if ancestor == current:
            return False
        current = ancestor


def classify(project: Project, kept: set[str]) -> Verdict:
    root = project.root
    if sys.platform == "win32":
        windows_root = PureWindowsPath(root)
        if not windows_root.is_absolute():
            return Verdict(False, "root path is not fully qualified")
        if windows_root == PureWindowsPath(windows_root.anchor):
            return Verdict(False, "root is a volume or share root", report=True)
    if not root or not os.path.isabs(root):
        return Verdict(False, "root path is not absolute")
    try:
        os.lstat(root)
        return Verdict(False, "root exists")
    except FileNotFoundError:
        pass
    except OSError as error:
        return Verdict(False, f"root cannot be checked ({error.strerror})", report=True)
    if normalize(root) in kept:
        return Verdict(False, "root is protected")
    parent = os.path.dirname(os.path.normpath(root))
    try:
        with os.scandir(parent) as entries:
            if next(entries, None) is not None:
                return Verdict(True, "root is missing")
        fallback = Verdict(False, "parent directory is empty; it may be an unmounted mount point", report=True)
    except FileNotFoundError:
        fallback = Verdict(False, "parent directory is missing; its volume may be unmounted", report=True)
    except OSError as error:
        return Verdict(False, f"parent directory cannot be read ({error.strerror})", report=True)
    in_checkout = inside_git_worktree(parent)
    if in_checkout is None:
        return Verdict(False, "an ancestor directory cannot be checked", report=True)
    if in_checkout:
        return Verdict(True, "root is missing inside an existing Git working tree")
    return fallback


def sessions_active() -> bool:
    if sys.platform == "win32":
        tasklist = shutil.which("tasklist.exe")
        if tasklist is None:
            return False
        try:
            probe = subprocess.run(
                [tasklist, "/FI", "IMAGENAME eq codebase-memory-mcp.exe", "/FO", "CSV", "/NH"],
                capture_output=True, text=True, errors="replace", check=False,
                timeout=LOOKUP_TIMEOUT_SECONDS,
            )
            if probe.returncode != 0:
                return False
            return any(
                len(row) == 5 and row[0].casefold() == "codebase-memory-mcp.exe"
                and row[1].isdigit()
                for row in csv.reader(probe.stdout.splitlines(), strict=True)
            )
        except (OSError, subprocess.TimeoutExpired, csv.Error):
            return False
    pgrep = shutil.which("pgrep")
    if pgrep is None:
        return False
    try:
        probe = subprocess.run(
            [pgrep, SESSION_PROBE], capture_output=True, check=False, timeout=LOOKUP_TIMEOUT_SECONDS
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return probe.returncode == 0


def binary_fault(cbm: str) -> str | None:
    """Return why the binary cannot start, or None if it can or the probe times out.

    CBM answers --version without the daemon admission gate that refuses other
    commands while a session runs.
    """
    try:
        result = subprocess.run(
            [cbm, "--version"],
            stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace",
            check=False, timeout=VERSION_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        return None
    except OSError as error:
        return f"could not start: {error}"
    if result.returncode == 0:
        return None
    detail = " ".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
    return f"--version exited {result.returncode}: {detail or 'no output'}"


def fail_or_skip(cbm: str, error: CbmError) -> int:
    fault = binary_fault(cbm)
    if fault:
        print(f"ERROR: codebase-memory-mcp binary {cbm} is broken: {fault}", file=sys.stderr)
        return 1
    if sessions_active():
        print(
            "WARNING: codebase-memory-mcp CLI failed while CBM sessions are active; "
            f"orphaned indexes were not pruned this run. {error}",
            file=sys.stderr,
        )
        return 0
    print(f"ERROR: {error}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="delete orphaned projects")
    parser.add_argument("--cbm", help="codebase-memory-mcp binary (default: resolve native binary)")
    parser.add_argument("--keep", action="append", default=[], metavar="PATH",
                        help="root path that is never deleted; repeatable")
    args = parser.parse_args(argv)

    cbm = args.cbm or resolve_cbm()
    if not cbm:
        print("INFO: native codebase-memory-mcp is not available; skipping index pruning.")
        return 0

    kept = {normalize(path) for path in args.keep}
    try:
        projects = list_projects(cbm)
    except CbmError as error:
        return fail_or_skip(cbm, error)

    orphans: list[tuple[Project, Verdict]] = []
    for project in projects:
        verdict = classify(project, kept)
        if verdict.delete:
            orphans.append((project, verdict))
        elif verdict.report:
            print(f"INFO: keeping {project.name} ({project.root}): {verdict.reason}")

    verb = "deleting" if args.apply else "would delete"
    for project, verdict in orphans:
        print(f"INFO: {verb} {project.name} ({project.root}): {verdict.reason}")
        if args.apply:
            try:
                run_tool(cbm, "delete_project", "--project", project.name)
            except CbmError as error:
                return fail_or_skip(cbm, error)

    summary = "deleted" if args.apply else "orphaned"
    print(f"INFO: codebase-memory-mcp: {len(orphans)} of {len(projects)} indexes {summary}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
