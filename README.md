# Composio Research Agent

[![CI](https://github.com/itzrahuldas/composio-research-agent/actions/workflows/ci.yml/badge.svg)](https://github.com/itzrahuldas/composio-research-agent/actions/workflows/ci.yml)

Take-home assignment for researching 100 requested apps as potential Composio toolkits, with a measured test of how well the agent reads vendor documentation.

## Results

Every version is scored on the same 77 checked values (18 apps, five fields). The first row reads nothing and always gives the most common label; it is the rival to beat.

<!-- results:start -->

| Version | `auth_methods` | `access` | `surface` | `mcp` | `verdict` | All values | Cost | Median time per app |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Always the most common answer | 12/17 | 12/17 | 12/15 | 11/11 | 9/17 | **56/77 (73%)** | free | no model call |
| Keyword version | 8/17 | 11/17 | 11/15 | 10/11 | 4/17 | **44/77 (57%)** | free | no model call |

Most common errors, with the number of apps:

- Keyword version: `verdict` says `ready_with_gate`, not `ready` (6); `auth_methods` says `key_or_token`, not `key_or_token; oauth2` (5); `access` says `gated`, not `self_serve` (3); `access` says `self_serve`, not `gated` (2).

<!-- results:end -->

The table comes from `python -m evals.evaluate report`. The rules are in [How the Scoring Works](#how-the-scoring-works).

The keyword version does worse than always giving the most common answer. Its weakest field is `verdict`. In 7 of its 13 wrong verdicts the right answer is `ready`, but words such as "contact sales" or "enterprise plan" somewhere on the page made it look gated. Language models have not been scored yet.

The deliverable is a single self-contained case study page: [`index.html`](index.html).

Short PDF summary: [`docs/composio_research_agent_summary.pdf`](docs/composio_research_agent_summary.pdf)

Live page: https://itzrahuldas.github.io/composio-research-agent/

Source repo: https://github.com/itzrahuldas/composio-research-agent

## What This Repo Contains

- `data/apps_research.csv` - final 100-app research matrix with category, auth, access gate, API surface, MCP server, buildability verdict, confidence and evidence URLs.
- `data/corrections.csv` - every value of the matrix that was corrected, with the July value, the new value, the date and the vendor page.
- `data/app_seeds.csv` - the 100-app seed list used by the live research agent.
- `src/agent.py` - actual web research agent: search/fetch/extract/critic loop with optional OpenAI and Composio hooks.
- `src/labels.py` - the fixed labels that the LLM step answers with and that the evaluation scores.
- `data/agent_runs/sample_5.json` - real first-pass agent output for a 5-app sample.
- `data/manual_verification.csv` - human verification sample showing first-pass misses and final repairs.
- `data/verification_field_audit.csv` - exact field-level misses and repairs with evidence links.
- `src/research_agent.py` - dependency-light research artifact generator and evidence URL checker.
- `evals/gold_set.csv` - the 135 checked values with their label, status and reason.
- `evals/evaluate.py` - runs and scores the versions. `evals/results/` holds every saved answer.
- `evals/pages.json` - address, size, hash and found search terms of the pages that every version read.
- `data/toolkit_queue.json` - generated Composio-style priority queue for what to build first.
- `index.html` - generated two-minute case-study page.
- `docs/composio_research_agent_summary.pdf` - 5-page submission summary PDF from July 2026. It keeps the July numbers.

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

Run the tests and the free accuracy check, as CI does:

```bash
pip install -r requirements-dev.txt
ruff check .
pytest
python -m evals.evaluate check
```

The check scores all saved answers and runs the keyword version again from the search terms saved in `evals/pages.json`. It fails if a score falls below its floor in `evals/floors.json`, or if the table above is out of date. It needs no key and no network. It does not see how a page is turned into search terms; `tests/test_page_reading.py` covers that on a small test page.

Score a language model. This costs money and needs `pip install -r requirements.txt` and `OPENAI_API_KEY` in `.env`:

```bash
python -m evals.evaluate fetch
python -m evals.evaluate keyword
python -m evals.evaluate llm --model gpt-6-luna --max-usd 0.50
python -m evals.evaluate report
python -m evals.evaluate accept
```

The run stops before a call that could pass `--max-usd`, counting everything already spent on that model. If a request fails, the same command continues where it stopped and does not pay twice for saved answers. The page texts stay on your computer because they belong to the vendors. Prices are in `evals/prices.json`.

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

- 72 apps are ready to build today with self-serve docs/credentials.
- 19 more are buildable after normal review, plan, admin or compliance gates.
- The hardest blockers cluster in ads/social review, finance/compliance, enterprise commerce and private data products.
- OAuth2 dominates multi-user SaaS, while API keys/bearer tokens dominate data, scraping, email and internal-platform APIs.
- 90 apps have an official MCP server. In July 2026 the matrix counted 19.
- The HTML now includes generated charts for verdict distribution, auth method frequency, blocker families and category-by-verdict buildability.

## Verification Result

Manual verification sampled 27 apps and 135 field checks across all 10 categories, with at least two apps per category and extra coverage on high-risk rows.

- First pass: 90/135 supported fields.
- Final repaired pass: 126/135 supported fields.
- Remaining uncertainty is explicitly labeled `Low` or `Medium` confidence in the HTML table.

The two totals are the column sums of `data/manual_verification.csv`; `python src/research_agent.py --build` puts them on the page.

On 30 December 2026 the values of the 19 fully supported apps were partly checked again: every `mcp` value and every gated `access` value on the vendors' pages, the other fields by searching the evidence pages for signs of a conflict. In 13 cases the vendor now says something that changes the label, eight of them in the `mcp` field. They are marked `contradicted` in `evals/gold_set.csv`, each with a link. Other values may be out of date too.

### Corrections in December 2026

The matrix and the case-study page now show the corrected values. `data/corrections.csv` logs 135 corrections in 83 apps, each with the July value and the vendor page that shows the new one.

- The `mcp` value was checked on the vendors' own pages for every app except Paygent Connect, for which no page about this exact product was found. A server counts as official if the vendor offers it for the product itself, betas and limited plans included. A server that only searches the docs, or that the vendor itself calls not yet available, does not count. LinkedIn's own MCP page needs a sign-in, so that value rests on the link on its developer home page and on a public launch post.
- The other fields were corrected only where that check or the evaluation showed a wrong value. More of them may be out of date.
- Nothing was tried out with a real account. The new values rest on what the vendors write.

The gold set keeps the July texts in `matrix_value`, and no label or score changed. The counts 90/135 and 126/135 above are also from July.

## How the Scoring Works

The rules were set before the first run. After the keyword run, a review took three more outdated values out and reworded the `verdict` definitions to match how the matrix uses the words. No label was changed, and no language model had been run.

**Gold set.** `evals/gold_set.csv` lists all 135 checked values with their label and status. 77 of them are scored:

| Status | Values | Reason |
|---|---:|---|
| `scored` | 77 | The manual check supported the value, and the re-check found nothing that changes its label. |
| `pending` | 40 | All values of the eight apps where the check found something unsupported. It found nine such values, but the files do not say which. |
| `contradicted` | 13 | The vendor's own pages now say something that changes the label. |
| `unreadable` | 4 | Salesforce's evidence pages return almost no text without JavaScript. |
| `no_single_label` | 1 | The text for Otter AI's `surface` fits no label. |

**Same input for every version.** The keyword version and the models read the same text: the evidence pages from the matrix, fetched once, at most 25,000 characters per page. The test measures how well a version reads pages, not how well it finds them.

**Labels.** The matrix is free text, so every answer is turned into fixed labels. Their full definitions are in `src/labels.py`, and the model gets the same definitions.

| Field | Labels | Right when |
|---|---|---|
| `auth_methods` | `oauth2`, `key_or_token` | both are given or left out correctly; other methods are not scored |
| `access` | `self_serve`, `gated`, `no_public_access` | the label is the same; a sandbox, trial or free tier counts as self-serve |
| `surface` | `http`, `graphql` | both are given or left out correctly; webhooks and SDKs are not scored |
| `mcp` | `official`, `none` | the label is the same; community servers count as `none` |
| `verdict` | `ready`, `ready_with_gate`, `outreach`, `not_buildable` | the label is the same |

**Points.** A value is right or wrong; there is no partial credit. "Unknown" counts as wrong, and so does an answer that is refused, cut off or in the wrong shape. A request that never got an answer is sent again. Accuracy is right values divided by scored values. The cost includes answers that could not be used.

**Rival to beat.** Every table includes a version that always gives the most common label of each field.

**Limits.** The labels come from July 2026 and the pages from December. A few labels were judgement calls; they carry a note in the file. Some answers may not be on the evidence pages at all, so 100% may be out of reach. All 11 scored `mcp` values are `official`, so that field cannot show false alarms. One value is worth 1.3 points, so small gaps between versions mean little.

## Notes on Honesty

Rows like Waterfall.io, Paygent Connect and PitchBook are intentionally not forced into "ready" status. If public docs or self-serve credentials were not verified, the blocker is the finding.
