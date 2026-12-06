"""Harbor 0.25.* task package builder."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from factory.models import FeatureCandidate, GeneratedTaskBundle, RepoAnalysis
from factory.verifier import LocalVerifyResult

_DOCKERFILE_TEMPLATE = """FROM python:3.12.16

WORKDIR /app

RUN ln -sf /bin/cat /usr/local/bin/less \\
    && git clone {repo_url}.git /app \\
    && git checkout {base_commit} \\
    && pip install --no-cache-dir flit_core==3.12.0 pytest==9.0.2 \\
    && pip install --no-cache-dir --no-build-isolation -e .
"""

_SOLVE_SH = """#!/bin/bash
set -euo pipefail
cd /app
git apply /solution/solution.patch
pip install --quiet --no-cache-dir --no-deps --no-build-isolation -e .
"""

_TEST_SH = """#!/bin/bash
set -u
cd /app
python3 /tests/evaluate.py
"""

_EVALUATE_PY = '''"""Harbor verifier evaluation script for click feature tasks.

Reward rules:
- Any regression failure in existing click tests => 0.0
- All new feature tests pass (and no regression failures) => 1.0
- Otherwise => passing_feature_tests / total_feature_tests
"""

from __future__ import annotations

import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

VERIFIER_DIR = Path("/logs/verifier")
TESTS_DIR = Path("/tests")
REPO_DIR = Path("/app")


def write_reward(value: float, summary: dict) -> None:
    VERIFIER_DIR.mkdir(parents=True, exist_ok=True)
    (VERIFIER_DIR / "reward.txt").write_text(f"{value:.6f}\\n", encoding="utf-8")
    (VERIFIER_DIR / "eval_summary.json").write_text(
        json.dumps(summary, indent=2) + "\\n", encoding="utf-8"
    )


def parse_junit(xml_path: Path) -> dict[str, str]:
    if not xml_path.exists():
        return {}
    tree = ET.parse(xml_path)
    results: dict[str, str] = {}
    for tc in tree.getroot().iter("testcase"):
        classname = tc.attrib.get("classname", "")
        name = tc.attrib.get("name", "")
        key = f"{classname}::{name}" if classname else name
        if tc.find("failure") is not None:
            results[key] = "failed"
        elif tc.find("error") is not None:
            results[key] = "error"
        elif tc.find("skipped") is not None:
            results[key] = "skipped"
        else:
            results[key] = "passed"
    return results


def main() -> int:
    VERIFIER_DIR.mkdir(parents=True, exist_ok=True)

    install_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--quiet",
            "--no-cache-dir",
            "--no-deps",
            "--no-build-isolation",
            "-e",
            str(REPO_DIR),
        ],
        cwd=REPO_DIR,
        capture_output=True,
        text=True,
    )
    if install_proc.returncode != 0:
        write_reward(
            0.0,
            {
                "error": "editable_install_failed",
                "stderr": install_proc.stderr,
                "stdout": install_proc.stdout,
            },
        )
        return 0

    fail_to_pass = json.loads(
        (TESTS_DIR / "fail_to_pass.json").read_text(encoding="utf-8")
    )
    pass_to_pass = json.loads(
        (TESTS_DIR / "pass_to_pass.json").read_text(encoding="utf-8")
    )

    reg_xml = VERIFIER_DIR / "regression_junit.xml"
    reg_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests",
            "-q",
            "--tb=short",
            f"--junitxml={reg_xml}",
        ],
        cwd=REPO_DIR,
        capture_output=True,
        text=True,
    )
    (VERIFIER_DIR / "regression_stdout.txt").write_text(
        reg_proc.stdout + "\\n" + reg_proc.stderr, encoding="utf-8"
    )

    reg_results = parse_junit(reg_xml)
    reg_failures = [k for k, v in reg_results.items() if v in ("failed", "error")]
    if reg_proc.returncode != 0 or reg_failures:
        write_reward(
            0.0,
            {
                "reward": 0.0,
                "reason": "regression_failure",
                "regression_returncode": reg_proc.returncode,
                "regression_failures": reg_failures[:50],
                "pass_to_pass_count": len(pass_to_pass),
                "fail_to_pass_count": len(fail_to_pass),
            },
        )
        return 0

    feat_xml = VERIFIER_DIR / "feature_junit.xml"
    feat_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            str(TESTS_DIR / "test_feature.py"),
            "-v",
            "--tb=short",
            f"--junitxml={feat_xml}",
        ],
        cwd=REPO_DIR,
        capture_output=True,
        text=True,
    )
    (VERIFIER_DIR / "feature_stdout.txt").write_text(
        feat_proc.stdout + "\\n" + feat_proc.stderr, encoding="utf-8"
    )

    feat_results = parse_junit(feat_xml)
    total_feat = len(fail_to_pass) if fail_to_pass else len(feat_results)
    passed_feat = sum(1 for v in feat_results.values() if v == "passed")

    if total_feat == 0 or not feat_results:
        reward = 0.0
    elif passed_feat == total_feat and feat_proc.returncode == 0:
        reward = 1.0
    else:
        reward = passed_feat / total_feat

    write_reward(
        reward,
        {
            "reward": reward,
            "regression_returncode": reg_proc.returncode,
            "regression_total": len(reg_results),
            "regression_failures": 0,
            "feature_returncode": feat_proc.returncode,
            "feature_passed": passed_feat,
            "feature_total": total_feat,
            "feature_results": feat_results,
        },
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''


def _write_lf(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content.replace("\r\n", "\n").encode("utf-8"))


def package_harbor_task(
    *,
    output_root: Path,
    candidate: FeatureCandidate,
    analysis: RepoAnalysis,
    bundle: GeneratedTaskBundle,
    verify_result: LocalVerifyResult,
) -> Path:
    """Emit a complete Harbor 0.25.* task directory under output_root/<slug>."""
    task_dir = output_root / candidate.slug
    if task_dir.exists():
        shutil.rmtree(task_dir)

    env_dir = task_dir / "environment"
    sol_dir = task_dir / "solution"
    tests_dir = task_dir / "tests"
    env_dir.mkdir(parents=True)
    sol_dir.mkdir(parents=True)
    tests_dir.mkdir(parents=True)

    _write_lf(task_dir / "instruction.md", bundle.instruction_md.strip() + "\n")

    task_toml = f"""schema_version = "1.4"

[task]
name = "click-task-factory/{candidate.slug}"
version = "1.0.0"
description = {json.dumps(candidate.summary)}
keywords = ["python", "click", "cli", "feature-development", {json.dumps(candidate.category)}]

[metadata]
repo = {json.dumps(analysis.repo_name)}
repo_url = {json.dumps(analysis.repo_url)}
base_commit = {json.dumps(analysis.base_commit)}
license = {json.dumps(analysis.license)}
language = "python"
test_runner = "pytest"
category = "feature_development"
feature_category = {json.dumps(candidate.category)}
difficulty = "medium"

[verifier]
environment_mode = "shared"
timeout_sec = 600.0

[agent]
timeout_sec = 600.0

[environment]
build_timeout_sec = 600.0
workdir = "/app"
"""
    _write_lf(task_dir / "task.toml", task_toml)

    dockerfile = _DOCKERFILE_TEMPLATE.format(
        repo_url=analysis.repo_url,
        base_commit=analysis.base_commit,
    )
    _write_lf(env_dir / "Dockerfile", dockerfile)

    _write_lf(sol_dir / "solution.patch", bundle.solution_patch)
    _write_lf(sol_dir / "solve.sh", _SOLVE_SH)

    _write_lf(tests_dir / "test.sh", _TEST_SH)
    _write_lf(tests_dir / "evaluate.py", _EVALUATE_PY)
    _write_lf(tests_dir / "test_feature.py", bundle.test_feature_py)

    f2p = verify_result.fail_to_pass or bundle.feature_test_names
    p2p = verify_result.pass_to_pass or analysis.baseline_tests
    _write_lf(tests_dir / "fail_to_pass.json", json.dumps(f2p, indent=2) + "\n")
    _write_lf(tests_dir / "pass_to_pass.json", json.dumps(p2p, indent=2) + "\n")

    return task_dir
