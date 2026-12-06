"""Static AST and git analysis of a local pallets/click repository."""

from __future__ import annotations

import ast
import subprocess
import sys
import tomllib
from pathlib import Path

from factory.models import ModuleSummary, RepoAnalysis


def _run_git(repo_path: Path, *args: str) -> str:
    return subprocess.check_output(
        ["git", "-C", str(repo_path), *args],
        text=True,
        encoding="utf-8",
    ).strip()


def _parse_module(mod_path: Path, repo_path: Path) -> ModuleSummary:
    source = mod_path.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(mod_path))
    classes: dict[str, list[str]] = {}
    functions: list[str] = []
    symbols: list[str] = []

    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            methods = [
                child.name
                for child in node.body
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            classes[node.name] = methods
            symbols.append(node.name)
            symbols.extend(methods)
            if node.name in ("Option", "Argument", "Parameter", "Command", "Group", "Context"):
                for child in node.body:
                    if (
                        isinstance(child, ast.FunctionDef)
                        and child.name == "__init__"
                    ):
                        symbols.extend(
                            arg.arg
                            for arg in child.args.args + child.args.kwonlyargs
                            if arg.arg != "self"
                        )
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            functions.append(node.name)
            symbols.append(node.name)

    rel_path = mod_path.relative_to(repo_path).as_posix()
    return ModuleSummary(
        name=mod_path.stem,
        rel_path=rel_path,
        classes=classes,
        functions=functions,
        symbols=sorted(set(symbols)),
        line_count=len(source.splitlines()),
    )


def _extract_public_exports(init_path: Path) -> list[str]:
    tree = ast.parse(init_path.read_text(encoding="utf-8"))
    exports: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                exports.append(alias.asname or alias.name)
    return sorted(set(exports))


def collect_baseline_tests(repo_path: Path, python_exe: str | None = None) -> list[str]:
    """Collect baseline pytest node IDs from the click repository."""
    exe = python_exe or sys.executable
    proc = subprocess.run(
        [exe, "-m", "pytest", "--collect-only", "-q"],
        cwd=repo_path,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Failed to collect baseline tests:\n{proc.stderr}\n{proc.stdout}")
    return [
        line.strip()
        for line in proc.stdout.splitlines()
        if "::" in line and not line.startswith("<")
    ]


def analyze_click_repo(
    repo_path: Path,
    *,
    python_exe: str | None = None,
    collect_tests: bool = False,
) -> RepoAnalysis:
    """Analyze modules, public API, metadata, and tests of local click clone."""
    repo_path = repo_path.resolve()
    base_commit = _run_git(repo_path, "rev-parse", "HEAD")
    pyproject = tomllib.loads((repo_path / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject.get("project", {})
    license_val = project.get("license", "BSD-3-Clause")
    if isinstance(license_val, dict):
        license_val = license_val.get("text", "BSD-3-Clause")

    src_dir = repo_path / "src" / "click"
    modules = [
        _parse_module(p, repo_path)
        for p in sorted(src_dir.glob("*.py"))
    ]
    public_exports = _extract_public_exports(src_dir / "__init__.py")
    test_files = sorted(
        p.relative_to(repo_path).as_posix()
        for p in (repo_path / "tests").rglob("test_*.py")
    )

    recent_commits_raw = _run_git(repo_path, "log", "-n", "25", "--oneline")
    recent_commits = [line.strip() for line in recent_commits_raw.splitlines() if line.strip()]
    try:
        main_commits_raw = _run_git(repo_path, "log", "-n", "25", "--oneline", "HEAD..origin/main")
        for line in main_commits_raw.splitlines():
            if line.strip():
                recent_commits.append(f"[origin/main] {line.strip()}")
    except subprocess.CalledProcessError:
        pass

    baseline_tests = (
        collect_baseline_tests(repo_path, python_exe=python_exe) if collect_tests else []
    )

    return RepoAnalysis(
        repo_path=str(repo_path),
        repo_name="pallets/click",
        repo_url="https://github.com/pallets/click",
        base_commit=base_commit,
        license=str(license_val),
        version=str(project.get("version", "unknown")),
        public_exports=public_exports,
        modules=modules,
        test_files=test_files,
        baseline_tests=baseline_tests,
        recent_commits=recent_commits,
    )
