# 3–5 Minute Demo Script — Click Harbor Coding Task Factory

**Target Runtime**: ~4 minutes  
**Goal**: Demonstrate an automated, repeatable Coding Task Factory that analyzes `pallets/click` (`8.5.1`), filters non-upstream diverse features, packages Harbor `0.25.*` tasks, and validates every task with `harbor run` (`nop` = `0.0`, `oracle` = `1.0`).

---

### [0:00 – 0:45] Problem & Architecture Overview
- **Speak**: "Our goal in Track 1 is an automated Coding Task Factory that reads a real repository—`pallets/click` at release tag `8.5.1`—and produces 5 distinct, realistic feature-development tasks in Harbor `0.25.*` format, validated automatically with `nop` (`0.0`) and `oracle` (`1.0`)."
- **Show**: Project layout (`run_pipeline.py`, `factory/`, `Dockerfile`, `outputs/`, `validation/`).
- **Highlight**:
  - `analyzer.py` AST-parses Click's modules and recent commits (`HEAD` and `origin/main`).
  - `ideator.py` enforces upstream-existence, offline-testability, and Jaccard/module diversity filtering.
  - `verifier.py` runs clean-checkout verification, confirms unpatched tests fail, runs Click's default `pytest` suite (`2351 passed, 107 skipped, 1 xfailed` on host; `2434 passed, 24 skipped, 1 xfailed` in Linux Docker, with `31000` stress tests excluded by repo default `addopts = "-m 'not stress'"`), and computes `fail_to_pass.json` and `pass_to_pass.json`.
  - `repair.py` feeds failure logs back to the LLM in a retry loop capped at 3.

---

### [0:45 – 1:45] Live Ideation, Upstream Check & Diversity Filter
- **Run**:
  ```bash
  python run_pipeline.py --ideate-only
  ```
- **Show**: Console output listing the 5 selected features across 5 distinct Click subsystems:
  1. `click-mutually-exclusive-options` (`Option` cross-parameter validation)
  2. `click-secret-redaction` (`Parameter`/`Option` error, help & `to_info_dict` masking)
  3. `click-keyvalue-param-type` (`click.KeyValue` `ParamType` + `multiple=True` dict merging)
  4. `click-help-sections` (`Command`/`Parameter` `help_section` grouping)
  5. `click-group-command-aliases` (`Group` command aliases, `NoSuchCommand` suggestions & completion)
- **Point out**: `validation/rejected_features.json` and `validation/selected_features.json`.

---

### [1:45 – 2:45] Inspecting a Generated Harbor Task Package
- **Show**: `outputs/click-mutually-exclusive-options/`:
  - `instruction.md`: Complete specification for the evaluated AI without leaking private helper names or solution code.
  - `task.toml`: `schema_version = "1.4"`, `base_commit = "cf19179e8e2fd54c601378cec9e0d21bb12b6fb1"`, `license = "BSD-3-Clause"`, `environment_mode = "shared"`.
  - `environment/Dockerfile`: Pinned `python:3.12.16`, `click` at `base_commit`, `pytest==9.0.2`.
  - `solution/solution.patch` + `solution/solve.sh`.
  - `tests/test_feature.py`, `tests/evaluate.py`, `tests/fail_to_pass.json`, `tests/pass_to_pass.json`.

---

### [2:45 – 3:45] Live Harbor Validation (`nop` & `oracle`) + Results Summary
- **Run** (or show live summary + one quick `oracle` run):
  ```bash
  harbor run -p outputs/click-help-sections -a oracle -k 1 -o /tmp/demo-oracle --no-delete -y
  ```
- **Show**: `validation/summary.json`:
  - All 5 tasks achieve **`nop = 0.0`** (0 baseline regressions) and **`oracle = 1.0`** (all feature tests pass, 0 regressions).
  - Mutation checks caught injected faults on 4/5 tasks (`click-keyvalue-param-type` surfaced a real edge-case insight on `UNSET` vs `None`).

---

### [3:45 – 4:15] Repeatability & Closing
- **Show**: `Dockerfile` + `README.md` single-command run:
  ```bash
  export GEMINI_API_KEY="..."
  python run_pipeline.py
  ```
- **Speak**: "API keys are strictly read from environment variables, every generated task runs offline inside Docker with Click's own `pytest` runner, and the entire pipeline is reproducible from a single command."
