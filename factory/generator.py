"""LLM-assisted generator for instruction.md, solution edits, and feature tests."""

from __future__ import annotations

import ast
import subprocess
from pathlib import Path

from factory.llm import LLMClient
from factory.models import FeatureCandidate, GeneratedTaskBundle, RepoAnalysis, rmtree_force


def _gather_module_context(repo_path: Path, rel_paths: list[str], max_chars: int = 24000) -> str:
    """Read targeted source files from click for prompt grounding."""
    seen: list[str] = []
    for p in rel_paths + ["src/click/__init__.py", "src/click/exceptions.py"]:
        if p not in seen and (repo_path / p).is_file():
            seen.append(p)

    chunks: list[str] = []
    budget = max_chars
    for rel in seen:
        text = (repo_path / rel).read_text(encoding="utf-8")
        if len(text) > budget and chunks:
            text = text[:budget] + "\n# ... truncated ...\n"
        chunks.append(f"=== FILE: {rel} ===\n{text}")
        budget -= len(text)
        if budget <= 0:
            break
    return "\n\n".join(chunks)


def apply_edits_and_diff(
    repo_path: Path,
    work_dir: Path,
    base_commit: str,
    edits: list[dict[str, str]],
) -> tuple[dict[str, str], str]:
    """Clone repo at base_commit, apply target/replacement edits, return modified files & git diff."""
    if work_dir.exists():
        rmtree_force(work_dir)
    subprocess.run(
        ["git", "clone", "--quiet", str(repo_path), str(work_dir)],
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(work_dir), "checkout", "--quiet", base_commit],
        check=True,
    )

    modified_files: dict[str, str] = {}
    for edit in edits:
        rel = edit["path"].lstrip("/")
        file_path = (work_dir / rel).resolve()
        if not file_path.is_relative_to(work_dir.resolve()):
            raise ValueError(f"Unsafe edit path outside repo: {rel}")

        if edit.get("full_content") is not None:
            new_text = edit["full_content"]
        else:
            current = file_path.read_text(encoding="utf-8") if file_path.exists() else ""
            target = edit["target"]
            replacement = edit["replacement"]
            if target == "":
                new_text = replacement
            elif target not in current:
                raise ValueError(f"Edit target not found in {rel}: {target[:120]!r}")
            else:
                new_text = current.replace(target, replacement, 1)

        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(new_text.replace("\r\n", "\n").encode("utf-8"))
        modified_files[rel] = new_text.replace("\r\n", "\n")

    diff = subprocess.check_output(
        ["git", "-C", str(work_dir), "diff"],
        text=True,
        encoding="utf-8",
    ).replace("\r\n", "\n")
    if not diff.strip():
        raise ValueError("Generated edits produced an empty git diff.")
    return modified_files, diff


def extract_test_function_names(test_source: str) -> list[str]:
    """Extract top-level pytest test function names from test_feature.py."""
    tree = ast.parse(test_source)
    names: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
            names.append(f"tests/test_feature.py::{node.name}")
    return names


def generate_task_bundle(
    candidate: FeatureCandidate,
    analysis: RepoAnalysis,
    repo_path: Path,
    work_dir: Path,
    llm: LLMClient,
) -> GeneratedTaskBundle:
    """Generate instruction.md, reference patch edits, and test_feature.py for a feature."""
    source_context = _gather_module_context(repo_path, candidate.target_modules)
    system_prompt = (
        "You are an expert Python & pallets/click engineer creating a Harbor benchmark task. "
        "Return strict JSON only. Ensure backward compatibility with all existing click tests "
        "(in particular, do NOT add new keys to Option/Command/ParamType.to_info_dict() or "
        "Option.get_help_extra() unless the new feature option is explicitly configured, so "
        "existing exact-dict assertions in tests/test_info_dict.py and tests/test_options.py pass)."
    )
    user_prompt = (
        f"Feature Specification:\n"
        f"- Slug: {candidate.slug}\n"
        f"- Title: {candidate.title}\n"
        f"- Category: {candidate.category}\n"
        f"- Summary: {candidate.summary}\n"
        f"- Target modules: {candidate.target_modules}\n"
        f"- Proposed symbols: {candidate.proposed_symbols}\n"
        f"- API surface: {candidate.api_surface}\n"
        f"- Behavior rules: {candidate.behavior_rules}\n"
        f"- Edge cases: {candidate.edge_cases}\n\n"
        f"Relevant click source files (base_commit {analysis.base_commit}):\n"
        f"{source_context}\n\n"
        "Produce a JSON object with keys:\n"
        "1. 'instruction_md': Complete Markdown task prompt for the evaluated AI. "
        "Specify exact public API signatures, validation rules, error types/messages, edge cases, "
        "help/introspection behavior, and `/app` working directory. MUST NOT leak private helper "
        "names, implementation code, or test code.\n"
        "2. 'edits': List of exact search-and-replace patches: "
        "[{'path': 'src/click/...', 'target': '<exact substring>', 'replacement': '<new code>'}].\n"
        "3. 'test_feature_py': Self-contained pytest file testing ONLY behaviors explicitly "
        "required in instruction_md, using `click.testing.CliRunner` and public click APIs. "
        "Must have at least 6 distinct `def test_*` functions, 100% offline, and all tests MUST "
        "FAIL on unpatched click and PASS with the edits.\n"
    )
    payload = llm.complete_json(
        stage=f"generate:{candidate.slug}",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        max_tokens=16384,
    )
    edits = payload["edits"]
    modified_files, diff = apply_edits_and_diff(
        repo_path=repo_path,
        work_dir=work_dir,
        base_commit=analysis.base_commit,
        edits=edits,
    )
    test_src = payload["test_feature_py"].replace("\r\n", "\n")
    return GeneratedTaskBundle(
        instruction_md=payload["instruction_md"].replace("\r\n", "\n"),
        modified_files=modified_files,
        test_feature_py=test_src,
        solution_patch=diff,
        feature_test_names=extract_test_function_names(test_src),
    )
