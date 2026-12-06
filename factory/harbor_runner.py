"""Harbor nop/oracle runner and optional mutation-testing verification."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from factory.models import rmtree_force


@dataclass
class HarborAgentRunResult:
    agent: str
    returncode: int
    reward: float | None
    eval_summary: dict | None
    stdout: str
    stderr: str


def _find_latest_file(root: Path, filename: str) -> Path | None:
    matches = sorted(root.rglob(filename), key=lambda p: p.stat().st_mtime, reverse=True)
    return matches[0] if matches else None


def run_harbor_check(
    *,
    task_dir: Path,
    agent: str,
    out_dir: Path,
    harbor_bin: str = "harbor",
) -> HarborAgentRunResult:
    """Invoke `harbor run -p <task_dir> -a <agent> -k 1 -o <out_dir> --no-delete -y`."""
    if out_dir.exists():
        rmtree_force(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        harbor_bin,
        "run",
        "-p",
        str(task_dir),
        "-a",
        agent,
        "-k",
        "1",
        "-o",
        str(out_dir),
        "--no-delete",
        "-y",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8")

    summary_path = _find_latest_file(out_dir, "eval_summary.json")
    eval_summary = (
        json.loads(summary_path.read_text(encoding="utf-8"))
        if summary_path and summary_path.exists()
        else None
    )

    reward: float | None = None
    reward_path = _find_latest_file(out_dir, "reward.txt")
    if reward_path and reward_path.exists():
        try:
            reward = float(reward_path.read_text(encoding="utf-8").strip())
        except ValueError:
            reward = None
    elif eval_summary and "reward" in eval_summary:
        reward = float(eval_summary["reward"])

    return HarborAgentRunResult(
        agent=agent,
        returncode=proc.returncode,
        reward=reward,
        eval_summary=eval_summary,
        stdout=proc.stdout,
        stderr=proc.stderr,
    )


def run_mutation_check(
    *,
    task_dir: Path,
    repo_path: Path,
    base_commit: str,
    scratch_dir: Path,
    python_exe: str | None = None,
) -> dict:
    """Apply solution.patch, inject a minimal behavioral mutation, and verify tests catch it."""
    exe = python_exe or sys.executable
    checkout = scratch_dir / "mutation_checkout"
    if checkout.exists():
        rmtree_force(checkout)
    subprocess.run(["git", "clone", "--quiet", str(repo_path), str(checkout)], check=True)
    subprocess.run(["git", "-C", str(checkout), "checkout", "--quiet", base_commit], check=True)

    patch_path = task_dir / "solution" / "solution.patch"
    subprocess.run(["git", "-C", str(checkout), "apply", str(patch_path)], check=True)

    # Identify added python lines inside patch and mutate a return/raise/comparison statement.
    patch_text = patch_path.read_text(encoding="utf-8")
    current_file: str | None = None
    mutated = False
    mutation_desc = "none"

    for line in patch_text.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:].strip()
        elif line.startswith("+") and not line.startswith("+++") and current_file:
            added = line[1:]
            stripped = added.strip()
            if not stripped or stripped.startswith("#"):
                continue
            target_path = checkout / current_file
            src = target_path.read_text(encoding="utf-8")
            if "raise UsageError(" in stripped or "raise BadParameter(" in stripped or "raise ValueError(" in stripped:
                mutated_line = re.sub(r"raise \w+\(.*\)", "pass", added)
                if added in src:
                    target_path.write_text(src.replace(added, mutated_line, 1), encoding="utf-8")
                    mutated = True
                    mutation_desc = f"{current_file}: replaced `{stripped}` with `pass`"
                    break
            elif stripped.startswith("if ") and stripped.endswith(":"):
                mutated_line = added.replace("if ", "if False and ", 1)
                if added in src:
                    target_path.write_text(src.replace(added, mutated_line, 1), encoding="utf-8")
                    mutated = True
                    mutation_desc = f"{current_file}: negated condition `{stripped}`"
                    break

    if not mutated:
        return {"executed": False, "caught": False, "mutation": "no_applicable_statement"}

    subprocess.run(
        [exe, "-m", "pip", "install", "--quiet", "--no-deps", "--no-build-isolation", "-e", str(checkout)],
        cwd=checkout,
        check=True,
    )
    feat_proc = subprocess.run(
        [exe, "-m", "pytest", str(task_dir / "tests" / "test_feature.py"), "-q"],
        cwd=checkout,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    _ = subprocess.run(
        [exe, "-m", "pip", "install", "--quiet", "--no-deps", "--no-build-isolation", "-e", str(repo_path)],
        cwd=repo_path,
        capture_output=True,
    )
    return {
        "executed": True,
        "caught": feat_proc.returncode != 0,
        "mutation": mutation_desc,
        "pytest_returncode": feat_proc.returncode,
    }
