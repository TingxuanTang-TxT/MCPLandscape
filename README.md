# MCP Landscape


## Repository layout

| Directory | Purpose |
|---|---|
| `collection/` | Companion utility to normalize and deduplicate exported marketplace listings |
| `extraction/` | Original multilingual static extraction code (Python, JavaScript, TypeScript, Go, Rust, Java, C#) |
| `taxonomy/` | Original design, classify, refine, MECE/leaf validation, embedding routing, database and quality audit implementation |
| `rq1/` | Functional landscape analysis of a released taxonomy snapshot |
| `rq2/` | Paired flat-list and taxonomy-guided MCP-Atlas retrieval runners and released inputs |
| `docs/` | Recognition patterns and source-level extraction strategy |
| `examples/` | Minimal demonstration source fixture |

## Quick checks (no external API calls)

Python 3.11+ is recommended.

```bash
python extraction/python_mcp_tool_extractor.py --project-dir examples --output - --no-project-tools --no-project-summary
python rq1/summarize_snapshot.py --output rq1_summary.csv
python -m compileall -q collection extraction taxonomy/src rq1 rq2/code
```

The extraction fixture is parsed statically and need not be imported or run. Language-specific native parsers require the corresponding toolchains (Node.js/TypeScript, Go, Rust, Java/Maven and .NET). See `docs/MCP_Tool_Recognition_Seven_Languages.md` and each extractor's `--help`.

## Taxonomy construction and mapping

Docker with Compose and PostgreSQL with pgvector are supported by the original implementation. For a fresh database, supply your own credentials in `taxonomy/.env` (never commit this file). The two-layer seed provided here is reconstructed from the released tree's first two levels, rather than the exact historical pre-construction seed.

```bash
cd taxonomy
cp .env.example .env
# Edit .env locally: set POSTGRES_PASSWORD and OPENAI_API_KEY; use smaller worker counts for a sample.
docker compose build
docker compose up -d postgres
./scripts/import_and_run.sh sample-run /absolute/path/to/tools.jsonl
./scripts/status.sh
```

Use the original extractors' JSONL output with fields `server_name`, `tool_name`, `description`, `signature`, and `return`. The workflow starts with eligible tools, grows the tree using separate design and pilot sets, and routes remaining tools through calibrated embedding and LLM classification. For frozen-taxonomy mapping and the independent audit, consult `scripts/classifier_only.sh` and `scripts/evaluate_taxonomy_quality.py --help`. Full-scale runs require substantial resources and model access. Configuration defaults are illustrative; historical experiment settings are described in the report.

Offline unit tests (requires dependencies):

```bash
cd taxonomy
python -m pip install -e . pytest
pytest -q
```

## RQ1 — Functional landscape

`rq1/released_taxonomy.zip` contains a released taxonomy snapshot. Its version and counts differ from the specific measurement snapshot reported in the final report; the summary utility reports the snapshot's actual counts, not hard-coded paper numbers. The original database-backed analysis is retained in `taxonomy/scripts/generate_rq1_assets.py` (requires the corresponding completed PostgreSQL taxonomy version and matplotlib/pandas). The original marketplace crawling scripts and the full historical corpus are not in the public source bundle; the companion collection utility accepts already exported listings and does not imply that it recreates the historical collection.

## RQ2 — Tool retrieval utility

The retrieval runners operate on the public MCP-Atlas benchmark (see the dataset card in `rq2/inputs/`). The released personalized subtree inputs cover the original, +30 and +50 candidate configurations. 

```bash
python -m pip install -r rq2/code/requirements.txt
python rq2/code/run_gpt55_offline_replay.py --help
python rq2/code/run_taxonomy_comparison.py --help
```


