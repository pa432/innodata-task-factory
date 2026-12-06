"""LLM-assisted feature ideation with upstream-existence, offline, and diversity filters."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from factory.llm import LLMClient
from factory.models import FeatureCandidate, RepoAnalysis, UpstreamCheckResult

_DISALLOWED_KEYWORDS = (
    "http://",
    "https://",
    "requests.",
    "urllib",
    "socket",
    "oauth",
    "api_key",
    "password_hash",
    "subprocess.Popen(['curl",
    "external server",
    "network access",
    "fix bug",
    "bugfix",
    "regression fix",
)


def check_not_upstream(
    candidate: FeatureCandidate,
    analysis: RepoAnalysis,
    repo_path: Path,
) -> UpstreamCheckResult:
    """Verify proposed symbols and behaviors do not already exist in click or origin/main."""
    all_existing_symbols = {
        sym for mod in analysis.modules for sym in mod.symbols
    } | set(analysis.public_exports)

    matched_symbols: list[str] = []
    src_texts: dict[str, str] = {}
    for py_file in (repo_path / "src" / "click").glob("*.py"):
        src_texts[py_file.name] = py_file.read_text(encoding="utf-8")

    # Also inspect origin/main if available so we reject features merged after base_commit.
    main_texts: dict[str, str] = {}
    for py_file in (repo_path / "src" / "click").glob("*.py"):
        rel = py_file.relative_to(repo_path).as_posix()
        proc = subprocess.run(
            ["git", "-C", str(repo_path), "show", f"origin/main:{rel}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if proc.returncode == 0:
            main_texts[py_file.name] = proc.stdout

    for sym in candidate.proposed_symbols:
        clean = sym.strip()
        if not clean:
            continue
        if clean in all_existing_symbols:
            matched_symbols.append(clean)
            continue
        pattern = re.compile(rf"\b{re.escape(clean)}\b")
        for content in (*src_texts.values(), *main_texts.values()):
            if pattern.search(content):
                matched_symbols.append(clean)
                break

    matched_commits: list[str] = []
    title_tokens = [
        t for t in re.findall(r"[a-z0-9_]+", candidate.title.lower()) if len(t) >= 5
    ]
    for commit in analysis.recent_commits:
        low = commit.lower()
        if any(sym.lower() in low for sym in candidate.proposed_symbols if len(sym) >= 4):
            matched_commits.append(commit)
        elif sum(1 for t in title_tokens if t in low) >= 2:
            matched_commits.append(commit)

    if matched_symbols or matched_commits:
        return UpstreamCheckResult(
            passed=False,
            reason=(
                f"Matched existing symbols={sorted(set(matched_symbols))} "
                f"or recent commits={matched_commits}"
            ),
            matched_symbols=sorted(set(matched_symbols)),
            matched_commits=matched_commits,
        )

    return UpstreamCheckResult(
        passed=True,
        reason="No proposed symbols or matching features found in base_commit or origin/main.",
    )


def is_offline_and_feature_scoped(candidate: FeatureCandidate) -> tuple[bool, str]:
    """Ensure candidate is a self-contained feature (not a bug fix or network task)."""
    blob = " ".join(
        [
            candidate.title,
            candidate.summary,
            *candidate.api_surface,
            *candidate.behavior_rules,
            *candidate.edge_cases,
        ]
    ).lower()
    for kw in _DISALLOWED_KEYWORDS:
        if kw in blob:
            return False, f"Disallowed keyword detected: {kw!r}"
    if not candidate.proposed_symbols or not candidate.behavior_rules:
        return False, "Missing proposed_symbols or behavior_rules."
    return True, "OK"


def _candidate_tokens(c: FeatureCandidate) -> set[str]:
    text = " ".join(
        [c.title, c.category, c.summary, *c.target_modules, *c.proposed_symbols, *c.api_surface]
    ).lower()
    return {t for t in re.findall(r"[a-z0-9_]+", text) if len(t) >= 3}


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def select_diverse_features(
    candidates: list[FeatureCandidate],
    k: int = 5,
    max_similarity: float = 0.45,
) -> list[FeatureCandidate]:
    """Greedy max-diversity selector across categories, target modules, and API tokens."""
    if len(candidates) <= k:
        return candidates

    selected: list[FeatureCandidate] = []
    remaining = list(candidates)
    used_categories: set[str] = set()
    used_modules: set[str] = set()

    while remaining and len(selected) < k:
        best_idx = 0
        best_score = -1e9
        for idx, cand in enumerate(remaining):
            toks = _candidate_tokens(cand)
            if not selected:
                score = 1.0 + 0.1 * len(cand.behavior_rules)
            else:
                sims = [_jaccard(toks, _candidate_tokens(s)) for s in selected]
                max_sim = max(sims)
                if max_sim > max_similarity:
                    score = -100.0 - max_sim
                else:
                    cat_bonus = 0.5 if cand.category not in used_categories else 0.0
                    new_mods = sum(1 for m in cand.target_modules if m not in used_modules)
                    mod_bonus = 0.4 * new_mods
                    score = (1.0 - max_sim) + cat_bonus + mod_bonus
            if score > best_score:
                best_score = score
                best_idx = idx

        chosen = remaining.pop(best_idx)
        chosen.diversity_score = round(best_score, 4)
        selected.append(chosen)
        used_categories.add(chosen.category)
        used_modules.update(chosen.target_modules)

    return selected


def ideate_candidates_with_llm(
    analysis: RepoAnalysis,
    llm: LLMClient,
    num_proposals: int = 10,
) -> list[FeatureCandidate]:
    """Use the LLM to propose candidate features based on RepoAnalysis."""
    module_brief = [
        {
            "module": m.rel_path,
            "classes": {cls: meths[:12] for cls, meths in m.classes.items()},
            "functions": m.functions[:15],
        }
        for m in analysis.modules
        if not m.name.startswith("_") or m.name == "_termui_impl"
    ]
    system_prompt = (
        "You are a senior maintainer of pallets/click designing realistic, non-trivial new "
        "features (NOT bug fixes) for click. Output valid JSON only."
    )
    user_prompt = (
        f"Repository: {analysis.repo_name} v{analysis.version} (base_commit {analysis.base_commit})\n"
        f"Public exports: {analysis.public_exports}\n"
        f"Modules: {module_brief}\n"
        f"Recent commits (do NOT duplicate these): {analysis.recent_commits[:20]}\n\n"
        f"Propose {num_proposals} distinct new feature ideas across different subsystems "
        "(Option validation, Group routing, Context/arg parsing, HelpFormatter, ParamType, "
        "Parameter redaction, ShellCompletion, etc.).\n"
        "Constraints:\n"
        "- Must NOT already exist in click or recent commits.\n"
        "- Must be 100% testable offline via pytest and CliRunner (no network, no external binaries).\n"
        "- Must preserve backward compatibility with existing click tests (especially test_info_dict).\n\n"
        "Return a JSON object with key 'candidates' containing a list of objects with keys:\n"
        "slug, title, category, summary, target_modules (list of relative paths like 'src/click/core.py'), "
        "proposed_symbols (list of NEW parameter/class/function/method names), "
        "api_surface (list of strings), behavior_rules (list of strings), edge_cases (list of strings)."
    )
    payload = llm.complete_json(
        stage="ideation",
        system_prompt=system_prompt,
        user_prompt=user_prompt,
    )
    raw_list = payload.get("candidates", payload) if isinstance(payload, dict) else payload
    return [FeatureCandidate.from_dict(item) for item in raw_list]


def filter_and_select_features(
    candidates: list[FeatureCandidate],
    analysis: RepoAnalysis,
    repo_path: Path,
    k: int = 5,
) -> tuple[list[FeatureCandidate], list[dict[str, str]]]:
    """Apply upstream-existence, offline-scope, and diversity filters to select k features."""
    accepted: list[FeatureCandidate] = []
    rejected: list[dict[str, str]] = []

    for cand in candidates:
        ok_scope, scope_reason = is_offline_and_feature_scoped(cand)
        if not ok_scope:
            rejected.append({"slug": cand.slug, "reason": scope_reason})
            continue
        uc = check_not_upstream(cand, analysis, repo_path)
        cand.upstream_check = uc
        if not uc.passed:
            rejected.append({"slug": cand.slug, "reason": uc.reason})
            continue
        accepted.append(cand)

    selected = select_diverse_features(accepted, k=k)
    return selected, rejected
