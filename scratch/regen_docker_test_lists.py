"""Regenerate pass_to_pass.json and fail_to_pass.json inside Linux Docker using docker cp."""

from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path.cwd()
TASKS = [
    "click-mutually-exclusive-options",
    "click-secret-redaction",
    "click-keyvalue-param-type",
    "click-help-sections",
    "click-group-command-aliases",
]


def parse_passed_from_junit(xml_text: str) -> tuple[list[str], dict[str, int]]:
    root = ET.fromstring(xml_text)
    passed: list[str] = []
    counts = {"passed": 0, "skipped": 0, "failed": 0, "error": 0}
    for tc in root.iter("testcase"):
        classname = tc.attrib.get("classname", "")
        name = tc.attrib.get("name", "")
        key = f"{classname}::{name}" if classname else name
        if tc.find("failure") is not None:
            counts["failed"] += 1
        elif tc.find("error") is not None:
            counts["error"] += 1
        elif tc.find("skipped") is not None:
            counts["skipped"] += 1
        else:
            counts["passed"] += 1
            passed.append(key)
    return passed, counts


def main() -> int:
    image_tag = "click-factory-base:8.5.1"
    print("Running baseline pytest inside Linux Docker (default addopts) ...", flush=True)
    base_cmd = (
        "pytest tests -q --junitxml=/tmp/base_reg.xml > /tmp/base_out.txt 2>&1; "
        "cat /tmp/base_out.txt >&2; cat /tmp/base_reg.xml"
    )
    proc = subprocess.run(
        ["docker", "run", "--rm", image_tag, "sh", "-c", base_cmd],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    print("Docker baseline pytest summary:\n" + "\n".join(proc.stderr.splitlines()[-5:]), flush=True)
    p2p_list, p2p_counts = parse_passed_from_junit(proc.stdout)
    print(f"Docker baseline parsed JUnit counts: {p2p_counts}, pass_to_pass len={len(p2p_list)}", flush=True)
    assert p2p_counts["failed"] == 0 and p2p_counts["error"] == 0

    for slug in TASKS:
        task_dir = ROOT / "outputs" / slug
        sol_dir = task_dir / "solution"
        tests_dir = task_dir / "tests"
        cname = f"click-regen-{slug}"
        subprocess.run(["docker", "rm", "-f", cname], capture_output=True)
        subprocess.run(
            ["docker", "create", "--name", cname, image_tag, "sleep", "300"],
            check=True,
            capture_output=True,
        )
        try:
            subprocess.run(["docker", "start", cname], check=True, capture_output=True)
            subprocess.run(["docker", "cp", str(sol_dir), f"{cname}:/solution"], check=True, capture_output=True)
            subprocess.run(["docker", "cp", str(tests_dir), f"{cname}:/tests"], check=True, capture_output=True)
            cmd = (
                "pytest /tests/test_feature.py -q >/tmp/unp.txt 2>&1; "
                "UNP_RC=$?; "
                "git apply /solution/solution.patch && "
                "pip install --quiet --no-cache-dir --no-deps --no-build-isolation -e . && "
                "pytest /tests/test_feature.py -v --junitxml=/tmp/feat.xml >/tmp/pat.txt 2>&1; "
                "PAT_RC=$?; "
                "echo \"UNP_RC=$UNP_RC PAT_RC=$PAT_RC\" >&2; "
                "cat /tmp/feat.xml"
            )
            tproc = subprocess.run(
                ["docker", "exec", cname, "sh", "-c", cmd],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
        finally:
            subprocess.run(["docker", "rm", "-f", cname], capture_output=True)

        f2p_list, f2p_counts = parse_passed_from_junit(tproc.stdout)
        print(f"[{slug}] {tproc.stderr.strip()} | f2p={len(f2p_list)} counts={f2p_counts}", flush=True)
        assert f2p_counts["failed"] == 0 and f2p_counts["error"] == 0 and f2p_counts["skipped"] == 0
        assert not any("stress" in x.lower() for x in f2p_list)
        assert not any("stress" in x.lower() for x in p2p_list)

        (tests_dir / "pass_to_pass.json").write_bytes(
            (json.dumps(p2p_list, indent=2) + "\n").encode("utf-8")
        )
        (tests_dir / "fail_to_pass.json").write_bytes(
            (json.dumps(f2p_list, indent=2) + "\n").encode("utf-8")
        )

    print("Successfully regenerated pass_to_pass.json and fail_to_pass.json in Docker for all 5 tasks!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
