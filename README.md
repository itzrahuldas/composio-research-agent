# Composio Research Agent

Take-home assignment for researching 100 requested apps as potential Composio toolkits.

The deliverable is a single self-contained case study page: [`index.html`](index.html).

Short PDF summary: [`docs/composio_research_agent_summary.pdf`](docs/composio_research_agent_summary.pdf)

Live page: https://itzrahuldas.github.io/composio-research-agent/

Source repo: https://github.com/itzrahuldas/composio-research-agent

## What This Repo Contains

- `data/apps_research.csv` - final 100-app research matrix with category, auth, access gate, API surface, MCP signal, buildability verdict, confidence and evidence URLs.
- `data/app_seeds.csv` - the 100-app seed list used by the live research agent.
- `src/agent.py` - actual web research agent: search/fetch/extract/critic loop with optional OpenAI and Composio hooks.
- `src/labels.py` - the fixed labels that the LLM step answers with and that the evaluation scores.
- `data/agent_runs/sample_5.json` - real first-pass agent output for a 5-app sample.
- `data/manual_verification.csv` - human verification sample showing first-pass misses and final repairs.
- `data/verification_field_audit.csv` - exact field-level misses and repairs with evidence links.
- `src/research_agent.py` - dependency-light research artifact generator and evidence URL checker.
- `data/toolkit_queue.json` - generated Composio-style priority queue for what to build first.
- `index.html` - generated two-minute case-study page.
- `docs/composio_research_agent_summary.pdf` - 5-page submission summary PDF.

## Run It

```bash
python3 src/research_agent.py --build
```

Run the actual research agent on a small sample:

```bash
python3 src/agent.py --limit 5 --max-pages 3 \
  --output data/agent_runs/sample_5.json \
  --csv-output data/agent_runs/sample_5.csv
```

> **Note on Scale**: The live agent is typically validated on 5-20 app samples to avoid duckduckgo rate limits and aggressive scraper blocking. The full 100-row matrix combines agent first-pass extraction with human-verified repairs (documented in `verification_field_audit.csv`).

Optional AI/tool path. Copy `.env.example` to `.env` and put your keys there; git ignores that file.

```bash
pip install -r requirements.txt
python3 src/agent.py --limit 5 --use-llm
python3 src/agent.py --limit 5 --use-composio
```

`OPENAI_MODEL` chooses the model (default `gpt-6-luna`). The model must answer in a fixed JSON shape: the labels in `src/labels.py` plus a few short texts. An answer that is refused, cut off or has another shape is not used. The row then keeps the keyword result and is marked `llm_failed`.

Optional evidence smoke check:

```bash
python3 src/research_agent.py --check-links --limit 40
```

Without `--limit`, the checker attempts every unique evidence URL. Some vendor docs block scripted requests, so the verification page focuses on human-checked field accuracy and keeps blocked links visible instead of pretending they passed.

## Agent Design

The workflow is a loop:

1. Seed the 100 app list with official doc hints.
2. Fetch/search likely docs and auth pages.
3. Extract structured fields: auth, access, API surface, MCP, verdict and blocker.
4. Critique likely hallucination zones: hidden APIs, partner portals, ads review, fintech compliance and enterprise commerce.
5. Repair rows with human-verified evidence and record misses in `data/manual_verification.csv`.

`src/agent.py` is the live first-pass researcher. `src/research_agent.py` renders the repaired, reviewer-facing case study from the verified data layer.

## Key Findings

- 66 apps are ready to build today with self-serve docs/credentials.
- 20 more are buildable after normal review, plan, admin or compliance gates.
- The hardest blockers cluster in ads/social review, finance/compliance, enterprise commerce and apps with no public API docs.
- OAuth2 dominates multi-user SaaS, while API keys/bearer tokens dominate data, scraping, email and internal-platform APIs.
- Official MCP/agent-ready surfaces now exist for several high-value targets, including Shopify, GitHub, Vercel, Cloudflare, Supabase, Linear, Otter and Consensus.
- The HTML now includes generated charts for verdict distribution, auth method frequency, blocker families and category-by-verdict buildability.

## Verification Result

Manual verification sampled 27 apps and 135 field checks across all 10 categories, with at least two apps per category and extra coverage on high-risk rows.

- First pass: 90/135 supported fields.
- Final repaired pass: 126/135 supported fields.
- Remaining uncertainty is explicitly labeled `Low` or `Medium` confidence in the HTML table.

The two totals are the column sums of `data/manual_verification.csv`; `python src/research_agent.py --build` puts them on the page.

On 30 December 2026 the 95 values of the 19 fully supported apps were compared with the vendors' own pages again. Ten no longer match, eight of them in the `mcp` field. They are marked `contradicted` in `evals/gold_set.csv`, each with a link. The matrix and the case-study page still show the July values.

## How the Scoring Works

These rules were written before any version was scored.

**Gold set.** `evals/gold_set.csv` lists all 135 checked values with their label and status. 80 of them are scored:

| Status | Values | Reason |
|---|---:|---|
| `scored` | 80 | The manual check supported the value and nothing contradicts it. |
| `pending` | 40 | All values of the eight apps where the check found something unsupported. It found nine such values, but the files do not say which. |
| `contradicted` | 10 | The vendor's own pages now say something else. |
| `unreadable` | 4 | Salesforce's evidence pages return almost no text without JavaScript. |
| `no_single_label` | 1 | The text for Otter AI's `surface` fits no label. |

**Same input for every version.** Each version reads the same text: the evidence pages from the matrix, fetched once, at most 25,000 characters per page. The test measures how well a version reads pages, not how well it finds them.

**Labels.** The matrix is free text, so every answer is turned into fixed labels. Their full definitions are in `src/labels.py`, and the model gets the same definitions.

| Field | Labels | Right when |
|---|---|---|
| `auth_methods` | `oauth2`, `key_or_token` | both are given or left out correctly; other methods are not scored |
| `access` | `self_serve`, `gated`, `no_public_access` | the label is the same; a sandbox, trial or free tier counts as self-serve |
| `surface` | `http`, `graphql` | both are given or left out correctly; webhooks and SDKs are not scored |
| `mcp` | `official`, `none` | the label is the same; community servers count as `none` |
| `verdict` | `ready`, `ready_with_gate`, `outreach`, `not_buildable` | the label is the same |

**Points.** A value is right or wrong; there is no partial credit. "Unknown", a refused answer and a failed call count as wrong. Accuracy is right values divided by scored values.

**Rival to beat.** Every table includes a version that always gives the most common label of each field.

**Limits.** The labels come from July 2026 and the pages from December. A few labels were judgement calls; they carry a note in the file. Some answers may not be on the evidence pages at all, so 100% may be out of reach. All 11 scored `mcp` values are `official`, so that field cannot show false alarms. One value is worth 1.25 points, so small gaps between versions mean little.

## Notes on Honesty

Rows like Pumble, FanBasis, Waterfall.io, Paygent Connect, PitchBook and NotebookLM are intentionally not forced into "ready" status. If public docs or self-serve credentials were not verified, the blocker is the finding.
