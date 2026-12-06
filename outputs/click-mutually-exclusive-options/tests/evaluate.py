"""Harbor verifier evaluation script for click feature tasks.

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
    (VERIFIER_DIR / "reward.txt").write_text(f"{value:.6f}\n", encoding="utf-8")
    (VERIFIER_DIR / "eval_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )


def parse_junit(xml_path: Path) -> dict[str, str]:
    """Return mapping of 'classname::name' or test name -> status ('passed'|'failed'|'error'|'skipped')."""
    if not xml_path.exists():
        return {}
    tree = ET.parse(xml_path)
    root = tree.getroot()
    results: dict[str, str] = {}
    for tc in root.iter("testcase"):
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

    # Ensure editable install reflects any edits in /app without hitting the network.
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
        reg_proc.stdout + "\n" + reg_proc.stderr, encoding="utf-8"
    )

    reg_results = parse_junit(reg_xml)
    reg_failures = [k for k, v in reg_results.items() if v in ("failed", "error")]
    # Also ensure pytest did not fail at collection/internal level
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
        feat_proc.stdout + "\n" + feat_proc.stderr, encoding="utf-8"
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
