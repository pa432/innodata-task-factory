"""Single-command automated pipeline for generating 5 Harbor tasks from pallets/click."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from factory.analyzer import analyze_click_repo
from factory.generator import generate_task_bundle
from factory.harbor_runner import run_harbor_check, run_mutation_check
from factory.ideator import filter_and_select_features, ideate_candidates_with_llm
from factory.llm import LLMClient, has_llm_credentials
from factory.models import FeatureCandidate, RepairAttempt, TaskValidationReport
from factory.packager import package_harbor_task
from factory.repair import repair_task_bundle
from factory.verifier import verify_bundle_clean_checkout


def _harbor_executable() -> str:
    candidate = Path(sys.executable).parent / "harbor"
    if candidate.exists():
        return str(candidate)
    win_candidate = Path(sys.executable).parent / "harbor.exe"
    if win_candidate.exists():
        return str(win_candidate)
    return shutil.which("harbor") or "harbor"


def _seed_candidates_for_filter_preview() -> list[FeatureCandidate]:
    """Structured candidate pool used only when running --ideate-only without an LLM key."""
    return [
        FeatureCandidate(
            slug="click-mutually-exclusive-options",
            title="Mutually Exclusive Option Groups",
            category="option_validation",
            summary="Declare mutually_exclusive groups on click.Option and enforce at most one provided option per group during Command.parse_args.",
            target_modules=["src/click/core.py", "src/click/types.py"],
            proposed_symbols=["mutually_exclusive"],
            api_surface=["Option(..., mutually_exclusive: Sequence[str] | str | None = None)"],
            behavior_rules=[
                "Accept None, str, or Sequence[str] (normalized to tuple[str, ...]) on Option.",
                "Count only COMMANDLINE, ENVIRONMENT, or PROMPT ParameterSource values as provided.",
                "Raise UsageError naming conflicting options and group name when >= 2 options in a group are supplied.",
                "Include mutually_exclusive metadata in get_help_extra/get_help_record/to_info_dict only when non-empty.",
            ],
            edge_cases=["Empty/non-str group names raise ValueError/TypeError; resilient_parsing and --help bypass conflict; parent Group vs subcommand groups stay isolated."],
        ),
        FeatureCandidate(
            slug="click-group-command-aliases",
            title="Group Subcommand Aliases",
            category="group_routing",
            summary="Register one or more command aliases on click.Group via add_command(..., aliases=...) and @group.command(aliases=...).",
            target_modules=["src/click/core.py", "src/click/shell_completion.py"],
            proposed_symbols=["aliases", "resolve_alias"],
            api_surface=["Group.add_command(cmd, name=None, aliases=None)", "@group.command(aliases=[...])"],
            behavior_rules=[
                "Resolve registered aliases to their canonical Command in Group.get_command and Group.resolve_command.",
                "Reject duplicate or colliding command/alias registrations with ValueError.",
                "Display aliases alongside primary command names in Group.format_commands help output.",
                "Include close-matching aliases in NoSuchCommand suggestions and optional completion metadata.",
            ],
            edge_cases=["Single str vs sequence of str; whitespace/empty alias rejection; Group.to_info_dict preserves compatibility when no aliases are registered."],
        ),
        FeatureCandidate(
            slug="click-response-file-args",
            title="Response / Argument File Expansion (fromfile_prefix_chars)",
            category="arg_preprocessing",
            summary="Support fromfile_prefix_chars on Command and Context to expand @args.txt response files into CLI tokens before parsing.",
            target_modules=["src/click/core.py"],
            proposed_symbols=["fromfile_prefix_chars"],
            api_surface=["Command(..., fromfile_prefix_chars: str | None = None)", "Context(..., fromfile_prefix_chars: str | None = None)"],
            behavior_rules=[
                "Expand tokens starting with any char in fromfile_prefix_chars by reading lines/shlex tokens from the referenced file path.",
                "Support escaping doubled prefix characters (e.g. @@literal -> @literal) and ignore blank/#-comment lines.",
                "Support nested response file references with cycle detection raising UsageError/FileError.",
                "Raise click.FileError when a referenced argument file does not exist or cannot be read.",
            ],
            edge_cases=["Missing file, recursive cycle A->B->A, relative paths, quoted multi-word values, -- end-of-options marker."],
        ),
        FeatureCandidate(
            slug="click-help-sections",
            title="Categorized Help Sections for Commands and Options",
            category="help_formatting",
            summary="Allow assigning help_section on Command and Parameter so --help groups commands and options into named sections.",
            target_modules=["src/click/core.py", "src/click/formatting.py"],
            proposed_symbols=["help_section"],
            api_surface=["Command(..., help_section: str | None = None)", "Parameter(..., help_section: str | None = None)"],
            behavior_rules=[
                "Group subcommands with help_section into named formatter sections in first-seen order in Group.format_commands.",
                "Group options with help_section into named formatter sections in Command.format_options.",
                "Keep uncategorized items under standard 'Commands' and 'Options' sections.",
                "Omit sections whose items are all hidden=True.",
            ],
            edge_cases=["Whitespace-only help_section validation, preserving default output unchanged when help_section is None, Command.to_info_dict compatibility."],
        ),
        FeatureCandidate(
            slug="click-keyvalue-param-type",
            title="Structured KeyValue ParamType",
            category="param_types",
            summary="Add a click.KeyValue ParamType for parsing KEY=VALUE pairs with configurable separator, sub-types, and duplicate-key policy.",
            target_modules=["src/click/types.py", "src/click/__init__.py", "src/click/core.py"],
            proposed_symbols=["KeyValue", "KeyValueParamType"],
            api_surface=["click.KeyValue(separator='=', key_type=None, value_type=None, on_duplicate='error')"],
            behavior_rules=[
                "Parse 'KEY=VALUE' strings into (key, value) tuples (or merged dict when multiple=True / convert_many) using configurable separator.",
                "Validate keys and values via optional key_type and value_type ParamTypes.",
                "Raise BadParameter when separator is missing or key is empty.",
                "Support shell completion and ParamType.to_info_dict() metadata.",
            ],
            edge_cases=["Values containing '=' (split once), duplicate keys under multiple=True ('error', 'last', 'list'), invalid on_duplicate value."],
        ),
        FeatureCandidate(
            slug="click-conditional-option-requires",
            title="Conditional Option Dependencies (requires / required_if)",
            category="parameter_dependencies",
            summary="Declare requires and required_if constraints on Option evaluated post-parse via ParameterSource.",
            target_modules=["src/click/core.py"],
            proposed_symbols=["required_if", "depends_on"],
            api_surface=["Option(..., requires=..., required_if=...)"],
            behavior_rules=[
                "If an option is provided via CLI/envvar/prompt, require all parameter names listed in requires to also be supplied.",
                "If required_if=(param, value) matches, require the target option to be supplied.",
            ],
            edge_cases=["Defaults do not trigger or satisfy requires; resilient_parsing skips enforcement."],
        ),
        FeatureCandidate(
            slug="click-secret-redaction",
            title="Redacted Secret Parameter Masking",
            category="security_redaction",
            summary="Add redact=True on Parameter/Option to mask sensitive values in BadParameter errors, show_default help, and to_info_dict.",
            target_modules=["src/click/core.py", "src/click/exceptions.py"],
            proposed_symbols=["redact"],
            api_surface=["Option(..., redact: bool = False)"],
            behavior_rules=[
                "Mask parameter values as '***' in BadParameter messages, show_default, and to_info_dict when redact=True.",
            ],
            edge_cases=["Does not alter actual parsed value passed to callback; leaves non-redacted options unchanged."],
        ),
        FeatureCandidate(
            slug="click-group-default-command",
            title="Group Default Subcommand Fallback",
            category="group_fallback",
            summary="Add default_command on click.Group to dispatch to a fallback subcommand when no subcommand token matches.",
            target_modules=["src/click/core.py"],
            proposed_symbols=["default_command"],
            api_surface=["Group(..., default_command: str | Command | None = None)"],
            behavior_rules=[
                "Fall back to default_command when invoked without a matching subcommand name while preserving group --help and explicit subcommands.",
            ],
            edge_cases=["Invalid default_command name, interaction with group options and invoke_without_command."],
        ),
    ]


def run_pipeline(
    *,
    repo_path: Path,
    outputs_dir: Path,
    validation_dir: Path,
    num_tasks: int = 5,
    max_retries: int = 3,
    model: str | None = None,
    ideate_only: bool = False,
    skip_harbor: bool = False,
    run_mutation: bool = True,
    features_file: Path | None = None,
) -> dict:
    """Execute the end-to-end Coding Task Factory pipeline."""
    repo_path = repo_path.resolve()
    outputs_dir = outputs_dir.resolve()
    validation_dir = validation_dir.resolve()
    scratch_root = validation_dir / "_scratch"
    validation_dir.mkdir(parents=True, exist_ok=True)
    outputs_dir.mkdir(parents=True, exist_ok=True)

    print(f"[1/6] Analyzing repository at {repo_path} ...")
    analysis = analyze_click_repo(
        repo_path,
        python_exe=sys.executable,
        collect_tests=not ideate_only,
    )
    (validation_dir / "repo_analysis.json").write_text(
        json.dumps(analysis.to_dict(), indent=2) + "\n", encoding="utf-8"
    )

    llm = LLMClient(model=model)

    print(f"[2/6] Ideating and filtering {num_tasks} distinct non-upstream features ...")
    if features_file and features_file.exists():
        raw = json.loads(features_file.read_text(encoding="utf-8"))
        selected = [FeatureCandidate.from_dict(item) for item in raw[:num_tasks]]
        rejected: list[dict[str, str]] = []
    else:
        if has_llm_credentials():
            candidates = ideate_candidates_with_llm(analysis, llm, num_proposals=max(10, num_tasks * 2))
        elif ideate_only:
            candidates = _seed_candidates_for_filter_preview()
        else:
            raise RuntimeError(
                "No LLM API key found in environment variables. Set GEMINI_API_KEY, "
                "OPENAI_API_KEY, ANTHROPIC_API_KEY, or OPENROUTER_API_KEY."
            )
        selected, rejected = filter_and_select_features(
            candidates, analysis, repo_path, k=num_tasks
        )

    selected_payload = [c.to_dict() for c in selected]
    (validation_dir / "selected_features.json").write_text(
        json.dumps(selected_payload, indent=2) + "\n", encoding="utf-8"
    )
    (validation_dir / "rejected_features.json").write_text(
        json.dumps(rejected, indent=2) + "\n", encoding="utf-8"
    )

    if ideate_only:
        print(f"Selected {len(selected)} features (ideate-only mode):")
        for idx, c in enumerate(selected, 1):
            uc = c.upstream_check.reason if c.upstream_check else "checked"
            print(f"  {idx}. [{c.slug}] {c.title} ({c.category}) -> {c.summary} | Upstream check: {uc}")
        return {"selected": selected_payload, "rejected": rejected}

    harbor_bin = _harbor_executable()
    reports: list[TaskValidationReport] = []

    for idx, candidate in enumerate(selected, 1):
        print(f"\n=== Task {idx}/{len(selected)}: {candidate.slug} ===")
        task_scratch = scratch_root / candidate.slug
        report = TaskValidationReport(slug=candidate.slug, title=candidate.title, status="pending", attempts=0)

        bundle = generate_task_bundle(
            candidate=candidate,
            analysis=analysis,
            repo_path=repo_path,
            work_dir=task_scratch / "gen_work",
            llm=llm,
        )

        success = False
        for attempt in range(max_retries + 1):
            report.attempts = attempt + 1
            print(f"  [4/6] Clean-checkout verification (attempt {attempt + 1}/{max_retries + 1}) ...")
            verify_res = verify_bundle_clean_checkout(
                bundle=bundle,
                repo_path=repo_path,
                base_commit=analysis.base_commit,
                scratch_dir=task_scratch / f"verify_{attempt}",
                python_exe=sys.executable,
            )
            report.patch_applied = verify_res.patch_applied
            report.unpatched_all_failed = verify_res.unpatched_all_failed
            report.regression_total = verify_res.regression_total
            report.regression_failures = verify_res.regression_failures
            report.feature_total = verify_res.feature_total
            report.feature_passed = verify_res.feature_passed
            report.fail_to_pass = verify_res.fail_to_pass or []
            report.pass_to_pass = verify_res.pass_to_pass or []

            if verify_res.ok:
                print(f"  [5/6] Packaging Harbor task -> outputs/{candidate.slug} ...")
                task_dir = package_harbor_task(
                    output_root=outputs_dir,
                    candidate=candidate,
                    analysis=analysis,
                    bundle=bundle,
                    verify_result=verify_res,
                )
                if skip_harbor:
                    success = True
                    break

                print("  [5/6] Running Harbor nop & oracle checks ...")
                nop_res = run_harbor_check(
                    task_dir=task_dir,
                    agent="nop",
                    out_dir=validation_dir / candidate.slug / "nop",
                    harbor_bin=harbor_bin,
                )
                oracle_res = run_harbor_check(
                    task_dir=task_dir,
                    agent="oracle",
                    out_dir=validation_dir / candidate.slug / "oracle",
                    harbor_bin=harbor_bin,
                )
                report.harbor_nop_reward = nop_res.reward
                report.harbor_oracle_reward = oracle_res.reward

                if nop_res.reward == 0.0 and oracle_res.reward == 1.0:
                    if run_mutation:
                        mut = run_mutation_check(
                            task_dir=task_dir,
                            repo_path=repo_path,
                            base_commit=analysis.base_commit,
                            scratch_dir=task_scratch / "mut",
                            python_exe=sys.executable,
                        )
                        report.mutation_caught = mut.get("caught")
                        (validation_dir / candidate.slug / "mutation.json").write_text(
                            json.dumps(mut, indent=2) + "\n", encoding="utf-8"
                        )
                    success = True
                    break

                stage_failed = "harbor_validation"
                error_log = (
                    f"nop_reward={nop_res.reward}, oracle_reward={oracle_res.reward}\n"
                    f"nop_summary={nop_res.eval_summary}\noracle_summary={oracle_res.eval_summary}\n"
                    f"nop_stderr={nop_res.stderr}\noracle_stderr={oracle_res.stderr}"
                )
            else:
                stage_failed = verify_res.stage_failed or "verification"
                error_log = verify_res.error_log

            report.errors.append(f"attempt {attempt + 1} ({stage_failed}): {error_log[:500]}")
            if attempt >= max_retries:
                break

            print(f"  [6/6] Repair loop attempt {attempt + 1}/{max_retries} ({stage_failed}) ...")
            report.repair_history.append(
                RepairAttempt(
                    attempt=attempt + 1,
                    stage_failed=stage_failed,
                    error_summary=error_log[:1000],
                )
            )
            bundle = repair_task_bundle(
                candidate=candidate,
                analysis=analysis,
                bundle=bundle,
                stage_failed=stage_failed,
                error_log=error_log,
                repo_path=repo_path,
                work_dir=task_scratch / f"repair_{attempt + 1}",
                llm=llm,
                attempt=attempt + 1,
            )

        report.status = "passed" if success else "failed"
        reports.append(report)
        task_val_dir = validation_dir / candidate.slug
        task_val_dir.mkdir(parents=True, exist_ok=True)
        (task_val_dir / "report.json").write_text(
            json.dumps(report.to_dict(), indent=2) + "\n", encoding="utf-8"
        )

    llm.write_log(validation_dir / "model_tool_log.json")
    summary = {
        "repo": analysis.repo_name,
        "base_commit": analysis.base_commit,
        "total_tasks": len(reports),
        "passed_tasks": sum(1 for r in reports if r.status == "passed"),
        "tasks": [r.to_dict() for r in reports],
    }
    (validation_dir / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description="Automated Click Harbor Coding Task Factory")
    parser.add_argument("--repo", type=Path, default=Path("repos/click"))
    parser.add_argument("--outputs", type=Path, default=Path("outputs"))
    parser.add_argument("--validation", type=Path, default=Path("validation"))
    parser.add_argument("--num-tasks", type=int, default=5)
    parser.add_argument("--max-retries", type=int, default=3)
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument("--ideate-only", action="store_true")
    parser.add_argument("--skip-harbor", action="store_true")
    parser.add_argument("--no-mutation", action="store_true")
    parser.add_argument("--features-file", type=Path, default=None)
    args = parser.parse_args()

    result = run_pipeline(
        repo_path=args.repo,
        outputs_dir=args.outputs,
        validation_dir=args.validation,
        num_tasks=args.num_tasks,
        max_retries=args.max_retries,
        model=args.model,
        ideate_only=args.ideate_only,
        skip_harbor=args.skip_harbor,
        run_mutation=not args.no_mutation,
        features_file=args.features_file,
    )
    if not args.ideate_only and result["passed_tasks"] != result["total_tasks"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
