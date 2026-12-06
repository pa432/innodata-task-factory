"""Clean-checkout verification and automatic fail_to_pass / pass_to_pass computation."""

from __future__ import annotations

import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from factory.models import GeneratedTaskBundle, rmtree_force


@dataclass
class LocalVerifyResult:
    """Results from verifying a generated task on a clean checkout."""

    ok: bool
    stage_failed: str | None
    error_log: str
    patch_applied: bool = False
    unpatched_all_failed: bool = False
    regression_total: int = 0
    regression_failures: int = 0
    feature_total: int = 0
    feature_passed: int = 0
    fail_to_pass: list[str] | None = None
    pass_to_pass: list[str] | None = None


def _parse_junit_node_statuses(xml_path: Path) -> list[tuple[str, str]]:
    if not xml_path.exists():
        return []
    tree = ET.parse(xml_path)
    out: list[tuple[str, str]] = []
    for tc in tree.getroot().iter("testcase"):
        classname = tc.attrib.get("classname", "")
        name = tc.attrib.get("name", "")
        node = f"{classname}::{name}" if classname else name
        if tc.find("failure") is not None:
            status = "failed"
        elif tc.find("error") is not None:
            status = "error"
        elif tc.find("skipped") is not None:
            status = "skipped"
        else:
            status = "passed"
        out.append((node, status))
    return out


def _clean_checkout(repo_path: Path, checkout_dir: Path, base_commit: str) -> None:
    if checkout_dir.exists():
        rmtree_force(checkout_dir)
    subprocess.run(
        ["git", "clone", "--quiet", str(repo_path), str(checkout_dir)],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(checkout_dir), "checkout", "--quiet", base_commit],
        check=True,
    )


def _install_editable(python_exe: str, checkout_dir: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            python_exe,
            "-m",
            "pip",
            "install",
            "--quiet",
            "--no-deps",
            "--no-build-isolation",
            "-e",
            str(checkout_dir),
        ],
        cwd=checkout_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def verify_bundle_clean_checkout(
    *,
    bundle: GeneratedTaskBundle,
    repo_path: Path,
    base_commit: str,
    scratch_dir: Path,
    python_exe: str | None = None,
) -> LocalVerifyResult:
    """Verify patch on a clean checkout, check unpatched failures, and compute F2P/P2P."""
    exe = python_exe or sys.executable
    scratch_dir.mkdir(parents=True, exist_ok=True)
    checkout_dir = scratch_dir / "clean_checkout"
    _clean_checkout(repo_path, checkout_dir, base_commit)

    patch_file = scratch_dir / "solution.patch"
    patch_file.write_bytes(bundle.solution_patch.replace("\r\n", "\n").encode("utf-8"))
    feat_file = scratch_dir / "test_feature.py"
    feat_file.write_bytes(bundle.test_feature_py.replace("\r\n", "\n").encode("utf-8"))

    # 1. Verify feature tests FAIL on unpatched clean checkout
    inst_unpatched = _install_editable(exe, checkout_dir)
    if inst_unpatched.returncode != 0:
        return LocalVerifyResult(
            ok=False,
            stage_failed="unpatched_install",
            error_log=inst_unpatched.stderr + "\n" + inst_unpatched.stdout,
        )

    unpatched_xml = scratch_dir / "unpatched_feat.xml"
    unpatched_proc = subprocess.run(
        [exe, "-m", "pytest", str(feat_file), "-v", "--tb=short", f"--junitxml={unpatched_xml}"],
        cwd=checkout_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    unpatched_statuses = _parse_junit_node_statuses(unpatched_xml)
    passing_on_base = [n for n, st in unpatched_statuses if st == "passed"]
    if not unpatched_statuses or passing_on_base:
        return LocalVerifyResult(
            ok=False,
            stage_failed="unpatched_feature_check",
            error_log=(
                f"Expected all feature tests to FAIL on unpatched base commit, "
                f"but passing_on_base={passing_on_base}, statuses={unpatched_statuses}\n"
                f"{unpatched_proc.stdout}\n{unpatched_proc.stderr}"
            ),
            unpatched_all_failed=False,
        )

    # 2. Apply patch cleanly to checkout
    apply_proc = subprocess.run(
        ["git", "-C", str(checkout_dir), "apply", str(patch_file)],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if apply_proc.returncode != 0:
        return LocalVerifyResult(
            ok=False,
            stage_failed="git_apply",
            error_log=apply_proc.stderr + "\n" + apply_proc.stdout,
            unpatched_all_failed=True,
        )

    inst_patched = _install_editable(exe, checkout_dir)
    if inst_patched.returncode != 0:
        return LocalVerifyResult(
            ok=False,
            stage_failed="patched_install",
            error_log=inst_patched.stderr + "\n" + inst_patched.stdout,
            patch_applied=True,
            unpatched_all_failed=True,
        )

    # 3. Run full existing regression suite and compute pass_to_pass
    reg_xml = scratch_dir / "regression.xml"
    reg_proc = subprocess.run(
        [exe, "-m", "pytest", "tests", "-q", "--tb=short", f"--junitxml={reg_xml}"],
        cwd=checkout_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    reg_statuses = _parse_junit_node_statuses(reg_xml)
    reg_failures = [n for n, st in reg_statuses if st in ("failed", "error")]
    pass_to_pass = [n for n, st in reg_statuses if st == "passed"]
    if reg_proc.returncode != 0 or reg_failures:
        return LocalVerifyResult(
            ok=False,
            stage_failed="regression_suite",
            error_log=(
                f"Regression failures ({len(reg_failures)}): {reg_failures[:25]}\n"
                f"{reg_proc.stdout[-4000:]}\n{reg_proc.stderr}"
            ),
            patch_applied=True,
            unpatched_all_failed=True,
            regression_total=len(reg_statuses),
            regression_failures=len(reg_failures),
            pass_to_pass=pass_to_pass,
        )

    # 4. Run feature tests on patched checkout and compute fail_to_pass
    feat_xml = scratch_dir / "patched_feat.xml"
    feat_proc = subprocess.run(
        [exe, "-m", "pytest", str(feat_file), "-v", "--tb=short", f"--junitxml={feat_xml}"],
        cwd=checkout_dir,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    feat_statuses = _parse_junit_node_statuses(feat_xml)
    fail_to_pass = [n for n, st in feat_statuses if st == "passed"]
    feat_failed = [n for n, st in feat_statuses if st != "passed"]
    if feat_proc.returncode != 0 or feat_failed or not fail_to_pass:
        return LocalVerifyResult(
            ok=False,
            stage_failed="feature_suite",
            error_log=(
                f"Feature tests failed ({len(feat_failed)}): {feat_failed}\n"
                f"{feat_proc.stdout}\n{feat_proc.stderr}"
            ),
            patch_applied=True,
            unpatched_all_failed=True,
            regression_total=len(reg_statuses),
            regression_failures=0,
            feature_total=len(feat_statuses),
            feature_passed=len(fail_to_pass),
            fail_to_pass=fail_to_pass,
            pass_to_pass=pass_to_pass,
        )

    # Restore editable install back to clean base repo
    _install_editable(exe, repo_path)

    return LocalVerifyResult(
        ok=True,
        stage_failed=None,
        error_log="",
        patch_applied=True,
        unpatched_all_failed=True,
        regression_total=len(reg_statuses),
        regression_failures=0,
        feature_total=len(feat_statuses),
        feature_passed=len(fail_to_pass),
        fail_to_pass=fail_to_pass,
        pass_to_pass=pass_to_pass,
    )
