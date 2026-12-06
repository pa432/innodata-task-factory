"""Capped retry repair loop feeding verification and Harbor failure logs back to the LLM."""

from __future__ import annotations

from pathlib import Path

from factory.generator import apply_edits_and_diff, extract_test_function_names
from factory.llm import LLMClient
from factory.models import FeatureCandidate, GeneratedTaskBundle, RepoAnalysis


def repair_task_bundle(
    *,
    candidate: FeatureCandidate,
    analysis: RepoAnalysis,
    bundle: GeneratedTaskBundle,
    stage_failed: str,
    error_log: str,
    repo_path: Path,
    work_dir: Path,
    llm: LLMClient,
    attempt: int,
) -> GeneratedTaskBundle:
    """Feed failure logs back to the LLM and return a repaired GeneratedTaskBundle."""
    system_prompt = (
        "You are repairing an automatically generated pallets/click Harbor task. "
        "Analyze the exact failure log and return valid JSON with updated 'instruction_md', "
        "'edits', and 'test_feature_py'. Keep existing click regression tests passing."
    )
    user_prompt = (
        f"Task: {candidate.slug} ({candidate.title})\n"
        f"Repair attempt: {attempt}\n"
        f"Failed stage: {stage_failed}\n"
        f"Failure log:\n{error_log[-6000:]}\n\n"
        f"Current instruction.md:\n{bundle.instruction_md}\n\n"
        f"Current solution.patch:\n{bundle.solution_patch[:6000]}\n\n"
        f"Current test_feature.py:\n{bundle.test_feature_py}\n\n"
        "Return JSON with:\n"
        "- 'instruction_md': updated specification if needed\n"
        "- 'edits': list of {'path': 'src/click/...', 'target': '<exact substring in clean base_commit>', 'replacement': '<new code>'}\n"
        "- 'test_feature_py': updated feature tests\n"
    )
    payload = llm.complete_json(
        stage=f"repair:{candidate.slug}:attempt_{attempt}",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        max_tokens=16384,
    )
    modified_files, diff = apply_edits_and_diff(
        repo_path=repo_path,
        work_dir=work_dir,
        base_commit=analysis.base_commit,
        edits=payload["edits"],
    )
    test_src = payload["test_feature_py"].replace("\r\n", "\n")
    return GeneratedTaskBundle(
        instruction_md=payload["instruction_md"].replace("\r\n", "\n"),
        modified_files=modified_files,
        test_feature_py=test_src,
        solution_patch=diff,
        feature_test_names=extract_test_function_names(test_src),
    )
