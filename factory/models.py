"""Shared data models for the task factory pipeline."""

from __future__ import annotations

import os
import shutil
import stat
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


def rmtree_force(path: Path) -> None:
    """Remove a directory tree, clearing read-only bits on Windows git packfiles."""
    if not path.exists():
        return

    def _on_exc(func, target, exc_info):
        os.chmod(target, stat.S_IWRITE)
        func(target)

    shutil.rmtree(path, onexc=_on_exc)


@dataclass
class ModuleSummary:
    """AST summary of a single Python module in the target repository."""

    name: str
    rel_path: str
    classes: dict[str, list[str]]
    functions: list[str]
    symbols: list[str]
    line_count: int


@dataclass
class RepoAnalysis:
    """Structured snapshot of the local pallets/click clone."""

    repo_path: str
    repo_name: str
    repo_url: str
    base_commit: str
    license: str
    version: str
    public_exports: list[str]
    modules: list[ModuleSummary]
    test_files: list[str]
    baseline_tests: list[str]
    recent_commits: list[str]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class UpstreamCheckResult:
    """Result of verifying a feature candidate does not exist upstream."""

    passed: bool
    reason: str
    matched_symbols: list[str] = field(default_factory=list)
    matched_commits: list[str] = field(default_factory=list)


@dataclass
class FeatureCandidate:
    """Candidate new feature / behavioral change for pallets/click."""

    slug: str
    title: str
    category: str
    summary: str
    target_modules: list[str]
    proposed_symbols: list[str]
    api_surface: list[str]
    behavior_rules: list[str]
    edge_cases: list[str]
    upstream_check: UpstreamCheckResult | None = None
    diversity_score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> FeatureCandidate:
        uc = data.get("upstream_check")
        return cls(
            slug=data["slug"],
            title=data["title"],
            category=data["category"],
            summary=data["summary"],
            target_modules=list(data.get("target_modules", [])),
            proposed_symbols=list(data.get("proposed_symbols", [])),
            api_surface=list(data.get("api_surface", [])),
            behavior_rules=list(data.get("behavior_rules", [])),
            edge_cases=list(data.get("edge_cases", [])),
            upstream_check=UpstreamCheckResult(**uc) if isinstance(uc, dict) else None,
            diversity_score=float(data.get("diversity_score", 0.0)),
        )


@dataclass
class GeneratedTaskBundle:
    """Generated instruction, file modifications, and feature tests before packaging."""

    instruction_md: str
    modified_files: dict[str, str]
    test_feature_py: str
    solution_patch: str = ""
    feature_test_names: list[str] = field(default_factory=list)


@dataclass
class RepairAttempt:
    """Single attempt record inside the capped repair loop."""

    attempt: int
    stage_failed: str
    error_summary: str
    fixed_files: list[str] = field(default_factory=list)


@dataclass
class TaskValidationReport:
    """Full verification & Harbor validation report for one task."""

    slug: str
    title: str
    status: str
    attempts: int
    patch_applied: bool = False
    unpatched_all_failed: bool = False
    regression_total: int = 0
    regression_failures: int = 0
    feature_total: int = 0
    feature_passed: int = 0
    fail_to_pass: list[str] = field(default_factory=list)
    pass_to_pass: list[str] = field(default_factory=list)
    harbor_nop_reward: float | None = None
    harbor_oracle_reward: float | None = None
    mutation_caught: bool | None = None
    repair_history: list[RepairAttempt] = field(default_factory=list)
    manual_fixes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
