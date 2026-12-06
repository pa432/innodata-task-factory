# Technical Explanation — Click Harbor Coding Task Factory

## 1. Architecture & Pipeline Design

The factory is structured as a modular Python package ([`factory/`](factory/)) orchestrated by [`run_pipeline.py`](run_pipeline.py):

1. **Repository Analysis ([`factory/analyzer.py`](factory/analyzer.py))**
   - Locks to `pallets/click` tag `8.5.1` (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`, `BSD-3-Clause`).
   - Uses Python `ast` to extract classes, methods, `__init__` parameter names, top-level functions, and public exports from `src/click/__init__.py`.
   - Captures recent commit history on both `HEAD` and `origin/main` so ideation does not propose features already added post-`8.5.1` (such as `Parameter.spec` or `CliRunner.invoke(..., context_settings=...)`).

2. **Ideation, Upstream-Existence Check & Diversity Strategy ([`factory/ideator.py`](factory/ideator.py))**
   - **Upstream-existence filter**: Checks proposed symbols and title tokens against the AST symbol table, regex scans of all `src/click/*.py` files on both `base_commit` and `origin/main`, and recent commit logs.
   - **Offline & scope filter**: Rejects bug fixes, network/HTTP/socket keywords, credential requirements, and incomplete specs.
   - **Diversity filter**: Greedy max-diversity selector using token-set Jaccard distance (`max_similarity = 0.45`) combined with bonuses for distinct feature `category` and distinct `target_modules`. This ensured the 5 selected tasks span 5 separate Click subsystems:
     1. `click-mutually-exclusive-options` (`Option` cross-parameter validation, `Command.parse_args`, `OptionHelpExtra`)
     2. `click-secret-redaction` (`Parameter`/`Option` error, help, and `to_info_dict` masking)
     3. `click-keyvalue-param-type` (`click.types.KeyValue` `ParamType` + `multiple=True` dict merging)
     4. `click-help-sections` (`Command`/`Parameter` `help_section` grouping in `format_options` and `format_commands`)
     5. `click-group-command-aliases` (`Group` subcommand alias registry, `NoSuchCommand` suggestions, and shell completion)

3. **Artifact Generation ([`factory/generator.py`](factory/generator.py))**
   - Rather than asking an LLM to emit fragile line-numbered unified diffs directly, the generator accepts structured search-and-replace `edits`, applies them to a clean checkout at `base_commit`, and computes `solution.patch` via `git diff`.
   - Prompts explicitly enforce backward compatibility with Click's `tests/test_info_dict.py` and `tests/test_options.py` exact-dict assertions (new metadata keys are emitted only when the new feature option is enabled).

4. **Clean-Checkout Verification & F2P/P2P Computation ([`factory/verifier.py`](factory/verifier.py))**
   - Clones `repos/click` at `base_commit` into an isolated directory.
   - Confirms **all** tests in `test_feature.py` fail on the unpatched base commit.
   - Applies `solution.patch`, installs editable (`pip install --no-deps --no-build-isolation -e .`), runs the full Click test suite using Click's default `pytest` options (no `--override-ini=addopts=`; `pyproject.toml` line 91 sets `addopts = "-m 'not stress'"`, excluding `31000` stress tests by repo default), and computes `pass_to_pass.json` and `fail_to_pass.json` directly from JUnit XML results:
     - **Host baseline (Windows)**: `2351 passed, 107 skipped, 1 xfailed` (`31000` deselected).
     - **Linux Docker baseline (`python:3.12.16`)**: `2434 passed, 24 skipped, 1 xfailed` (`31000` deselected; `pass_to_pass.json` contains all `2434` passing tests, with 0 stress-marked tests).

5. **Harbor `0.25.*` Packaging & Reward Rules ([`factory/packager.py`](factory/packager.py))**
   - Inspected directly from the installed `harbor==0.25.0` package (`TaskPaths`, `TaskConfig`, `OracleAgent`, `Verifier`).
   - Uses `verifier.environment_mode = "shared"` so `/tests/test.sh` evaluates `/app` after the agent (or `OracleAgent` running `/solution/solve.sh`) modifies the repository.
   - `tests/evaluate.py` enforces the exact reward contract:
     - Any regression failure in Click's existing suite -> `0.0`
     - All feature tests pass (and `0` regression failures) -> `1.0`
     - Partial feature pass -> `passed_feature_tests / total_feature_tests`

6. **Capped Repair Loop ([`factory/repair.py`](factory/repair.py))**
   - On any verification or Harbor validation failure, feeds the failed stage name and truncated stdout/stderr/JUnit logs back to the LLM to regenerate `instruction.md`, `edits`, and `test_feature.py`, capped at `max_retries = 3`.

---

## 2. Reused Components
- **Harbor (`harbor==0.25.0`)**: CLI runner (`harbor run`), `NopAgent`, `OracleAgent`, `Verifier`, `TaskConfig`.
- **`litellm`**: Multi-provider LLM completion client bundled with Harbor.
- **`pallets/click` (`8.5.1`)**: Unmodified upstream repository, `flit_core==3.12.0` build backend, and `pytest==9.0.2` test suite.

---

## 3. Assumptions & Generation Mode Note
- **Environment**: Target tasks assume offline Linux Docker containers (`python:3.12.16`) after image build; all external network calls (`git clone`, `pip install`) happen during `docker build`, never during agent or verifier execution.
- **No external LLM API key in build environment**: During this hackathon build, no external LLM API key (`GEMINI_API_KEY`, `OPENAI_API_KEY`, etc.) was set in the environment. Accordingly, the 5 task bundles in `outputs/` were authored using the assistant model (Gemini) and passed through the exact same programmatic `factory.verifier`, `factory.packager`, `factory.harbor_runner`, and `harbor run` (`nop`/`oracle`/mutation) stages. Setting an API key env var enables fully autonomous `litellm` generation via `python run_pipeline.py`.

---

## 4. Real Failure Cases Encountered & Resolved

1. **`apt-get` Proxy/SSL Failure in `python:3.12-slim` (Harbor `nop` exception)**
   - *Symptom*: `apt-get update` failed with `403 Forbidden [IP: 179.168.0.1 8090]` over HTTP and SSL verification errors over HTTPS.
   - *Fix*: Switched task `environment/Dockerfile` to pinned `python:3.12.16`, which already includes `git`.
2. **Missing `less` Binary in `python:3.12.16` (Initial `oracle` reward = `0.0`)**
   - *Symptom*: 24 existing Click tests in `tests/test_utils/test_echo_via_pager.py` (`test_echo_via_pager[*-less*]`) failed inside the minimal container because `less` was absent on `PATH`, triggering the regression gate (`reward = 0.0`).
   - *Fix*: Added `ln -sf /bin/cat /usr/local/bin/less` in `environment/Dockerfile` (since `echo_via_pager` tests pipe stdin to `less` with `stdout` redirected to a temp file), restoring `2459` baseline tests with `0` failures.
3. **PowerShell UTF-16LE `git diff` & Windows Read-Only `.git` Packfiles**
   - *Symptom*: PowerShell `>` redirection wrote UTF-16LE BOM patches rejected by `git apply` in Linux; `shutil.rmtree` raised `PermissionError` on `.git/objects/pack/*.idx`.
   - *Fix*: Generated patches via Python `subprocess` with UTF-8 + LF (`\n`) normalization and added `rmtree_force` in `factory/models.py`.
4. **Click `Parameter.process_value` `UNSET` Bypass on `multiple=True` (`click-keyvalue-param-type`)**
   - *Symptom*: When no `-D` option was passed, `Parameter.process_value` converted `UNSET` directly to `()` without calling `type_cast_value`, causing `test_keyvalue_multiple_duplicate_error` to receive `[]` instead of `{}`.
   - *Fix*: Updated `Parameter.process_value` to initialize `UNSET` to `{}` when `self.multiple and isinstance(self.type, types.KeyValue)`.
5. **Mutation Testing Insight (`click-keyvalue-param-type`)**
   - Automated mutation testing negated `if self.multiple and isinstance(self.type, types.KeyValue):` inside `type_cast_value`'s `value is None` branch (`caught: False`), revealing that `process_value` already intercepts `UNSET` before `type_cast_value` unless `default=None` is explicitly passed. The other 4 tasks all caught their injected mutations (`caught: True`).

---

## 5. Models & Tools Inventory
- **Assistant Model**: Gemini (via Antigravity IDE)
- **Pipeline LLM Integration**: `litellm>=1.92.0` (env-var configured)
- **Evaluation & Container Tooling**: `harbor==0.25.0`, `Docker Desktop 29.10.1`, `python:3.12.16`, `Python 3.14.7`, `pytest==9.0.2`, `flit_core==3.12.0`, `git` (`2.55.0` / `2.47.3`)
