# Click Harbor Coding Task Factory

Automated task-generation pipeline for the **Innodata AI Hackathon (Track 1: Coding Task Factory)**.  
Reads a local clone of [`pallets/click`](https://github.com/pallets/click) at release tag **`8.5.1`** (`cf19179e8e2fd54c601378cec9e0d21bb12b6fb1`) and produces **5 distinct, offline-testable feature-development task packages** in the **Harbor `0.25.*`** format.

---

## Repository Structure

```text
innodata-task-factory/
├── README.md
├── TECHNICAL_EXPLANATION.md
├── DEMO_SCRIPT.md
├── Dockerfile                  # Clean Dockerized pipeline runner
├── requirements.txt            # harbor==0.25.0, litellm>=1.92.0, pytest==9.0.2, flit_core==3.12.0
├── run_pipeline.py             # Single-command CLI orchestrator
├── factory/
│   ├── __init__.py
│   ├── analyzer.py             # AST module/API/symbol/test analyzer for repos/click
│   ├── generator.py            # LLM-driven spec, edit-to-diff patch, and pytest generator
│   ├── harbor_runner.py        # Harbor nop/oracle runner + mutation check
│   ├── ideator.py              # LLM ideation + upstream-existence, offline, and diversity filters
│   ├── llm.py                  # litellm wrapper (env-var API keys only) + call logger
│   ├── models.py               # Shared dataclasses & rmtree_force helper
│   ├── packager.py             # Harbor 0.25.* task packager
│   ├── repair.py               # Capped retry loop (max_retries=3)
│   └── verifier.py             # Clean-checkout verification + fail_to_pass/pass_to_pass computation
├── repos/
│   └── click/                  # Clean pallets/click clone at cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
├── outputs/                    # 5 validated Harbor task packages
│   ├── click-mutually-exclusive-options/
│   ├── click-secret-redaction/
│   ├── click-keyvalue-param-type/
│   ├── click-help-sections/
│   └── click-group-command-aliases/
└── validation/                 # Harbor nop/oracle logs, mutation results, summary.json
```

---

## Setup & Environment Variables

### Prerequisites
- Python `>=3.12` (developed on Python `3.14.7`; task & pipeline containers use `python:3.12.16`)
- Docker Desktop / Docker Engine running (`linux/x86_64` containers)
- `git`

### Local Installation
```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Clone `pallets/click` at Base Commit (if not already present)
```bash
git clone https://github.com/pallets/click.git repos/click
git -C repos/click checkout cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
```

### LLM API Keys (Environment Variables Only)
No secrets are stored or committed. Set **one** of the following environment variables before running full LLM generation:
- `GEMINI_API_KEY` (or `GOOGLE_API_KEY`) — defaults to `gemini/gemini-2.5-pro`
- `OPENAI_API_KEY` — defaults to `gpt-4.1`
- `ANTHROPIC_API_KEY` — defaults to `anthropic/claude-sonnet-4-20250514`
- `OPENROUTER_API_KEY` — defaults to `openrouter/anthropic/claude-sonnet-4`
- Optional override: `FACTORY_LLM_MODEL` (or `--model <name>`)

---

## Running the Pipeline

### 1. Analysis + Ideation + Upstream/Diversity Filter Preview (No API Key Required)
```bash
python run_pipeline.py --ideate-only
```

### 2. Full End-to-End Run (Generate, Verify, Package, Harbor `nop`/`oracle`, Repair Loop, Mutation)
```bash
export GEMINI_API_KEY="your-key-here"
python run_pipeline.py --repo repos/click --outputs outputs --validation validation --num-tasks 5 --max-retries 3
```

### 3. Running in Docker
```bash
docker build -t click-task-factory .
docker run --rm \
  -e GEMINI_API_KEY="$GEMINI_API_KEY" \
  -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD/outputs:/workspace/outputs" \
  -v "$PWD/validation:/workspace/validation" \
  click-task-factory --skip-harbor
```
*(Omit `--skip-harbor` when mounting `/var/run/docker.sock` if `harbor` inside the container should invoke sibling Docker builds.)*

### 4. Validating Individual Task Packages with Harbor
```bash
harbor run -p outputs/click-mutually-exclusive-options -a nop -k 1 -o validation/click-mutually-exclusive-options/nop --no-delete -y
harbor run -p outputs/click-mutually-exclusive-options -a oracle -k 1 -o validation/click-mutually-exclusive-options/oracle --no-delete -y
```

---

### Baseline Test Suite (`pallets/click` at `8.5.1`)
Every task's test runner uses Click's default `pytest` configuration (`pyproject.toml` line 91 sets `addopts = "-m 'not stress'"`; no `--override-ini=addopts=` is used), excluding the `31000` stress-marked tests by repo default:
- **Host (Windows)**: `2351 passed, 107 skipped, 1 xfailed` (`31000` stress tests deselected)
- **Linux Docker (`python:3.12.16`)**: `2434 passed, 24 skipped, 1 xfailed` (`31000` stress tests deselected; `pass_to_pass.json` contains all `2434` passing tests and zero stress-marked tests)

## Generated Tasks & Observed Validation Results

See [`validation/summary.json`](validation/summary.json) for machine-readable results across all 5 tasks:

| Task | `nop` Reward | `oracle` Reward | Feature Tests | Regressions | Retries | Mutation Caught |
|---|---:|---:|---:|---:|---:|---|
| `click-mutually-exclusive-options` | 0.0 | 1.0 | 8 / 8 | 0 | 0 | `True` |
| `click-secret-redaction` | 0.0 | 1.0 | 6 / 6 | 0 | 0 | `True` |
| `click-keyvalue-param-type` | 0.0 | 1.0 | 6 / 6 | 0 | 0 | `False` |
| `click-help-sections` | 0.0 | 1.0 | 6 / 6 | 0 | 0 | `True` |
| `click-group-command-aliases` | 0.0 | 1.0 | 6 / 6 | 0 | 0 | `True` |

---

## Models & Tools Used
- **Assistant Model (task authoring, pipeline implementation, debugging)**: Gemini (via Antigravity IDE)
- **Pipeline LLM Client (for repeatable judge runs)**: `litellm>=1.92.0` (configured via env vars)
- **Tools & Packages**: `harbor==0.25.0`, `Python 3.14.7` (host), `python:3.12.16` (Docker), `pytest==9.0.2`, `flit_core==3.12.0`, `Docker Desktop 29.10.1`, `git` (`2.55.0` host / `2.47.3` container)
