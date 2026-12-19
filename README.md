
# AI Product Ops — 100 App Research Agent

## What this is
A repeatable research pipeline for the Composio take-home. It searches official-domain documentation, fetches evidence, classifies authentication/access/API/MCP signals, runs a fresh verification sample, computes patterns, and generates one self-explanatory HTML case study.

## Important honesty rule
Do not invent accuracy numbers or evidence. The automated classifier is a first pass. The sampled rows must be checked by a human against the linked documentation before claiming final accuracy.

## View or rebuild the saved report offline

Run these commands from the repository root with Python 3. No package
installation, credentials, web searches, or live verification are needed.
The rebuild uses the checked-in result and verification snapshots and rewrites
only `public/index.html`; it does not update the evidence in them.

```sh
python run.py --offline-report
python -m http.server 8000 --directory public
```

Open http://localhost:8000. Skip the first command if you only want to see
the existing HTML. Use the live setup below to collect new research.

## Setup for live research (Windows PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
copy .env.example .env
```

## Run
```powershell
python run.py
```

For a quick smoke test:
```powershell
python run.py --limit 3 --sample 2
```

Outputs:
- `data/research_results.json`
- `data/verification.json`
- `data/analysis.json`
- `public/index.html`

## Optional LLM enrichment
The pipeline does not require an LLM to execute. If an LLM key is available, set it in `.env`. OpenAI is attempted first in `auto` mode. If the OpenAI account has insufficient quota, the pipeline falls back to deterministic extraction; it does not pretend the LLM ran.

## Verification loop
1. Run the pipeline.
2. Open `data/verification.json`.
3. For each sampled app, open the evidence URLs.
4. Check the claims against the actual docs.
5. Fill `human_review.csv`.
6. Rerun the report and use the resulting human accuracy only if you actually performed those checks.

## Composio angle
The assignment is about determining whether an app can become an agent toolkit. Composio's current docs describe sessions, managed authentication and hosted MCP endpoints. The research pipeline therefore treats API/auth/access/MCP as separate dimensions rather than using a single buildability label.
