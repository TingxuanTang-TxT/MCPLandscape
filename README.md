# MCP Landscape

| Directory | Contents |
| --- | --- |
| [`data/collected/`](data/collected/) | Public MCP-Atlas benchmark snapshot, dataset card, and source manifest |
| [`data/processed/`](data/processed/) | MCP-Atlas tool mappings, routing definitions, and paired personalized subtree inputs |
| [`taxonomy/`](taxonomy/) | Released taxonomy tree and reconstructed two-layer seed |
| [`multiagent/`](multiagent/) | Designer, Classifier, Refiner, MECE Validator, Leaf Validator, and the workflow that runs them |
| [`rq1/`](rq1/) | Functional landscape analysis and figures |
| [`rq2/`](rq2/) | Tool retrieval runners, paired manifest preparation, and scoring |

## Data and taxonomy

The collected benchmark is the 500-task CC BY 4.0 public split from Scale AI. Its source revision and SHA-256 are recorded in the [source manifest](data/collected/mcp_atlas/source_manifest.json). Processed inputs include 220 tool mappings and three versions of the personalized subtrees for the same 100 tasks (original, +30, and +50). The full historical marketplace crawl and extracted tool corpus are outside this release.

The [released taxonomy](taxonomy/taxonomy.json) is a JSON tree with node definitions, splitting dimensions, and tool counts. Its counts refer to the released snapshot. The final report uses a separate measurement snapshot. The [seed](taxonomy/mcp_server_two_layer_taxonomy.md) was reconstructed from the first two layers of the released tree.

## Multiagent taxonomy construction

See [multiagent setup](multiagent/README.md) for the expected tool records, Docker workflow, and unit tests.

## RQ1 · Functional landscape

Summarize the released snapshot with Python 3.11 or newer.

```bash
python rq1/summarize_snapshot.py --output rq1_summary.csv
```

`rq1/generate_rq1_assets.py` generates database-backed tables and figures for a completed taxonomy run. It requires the corresponding PostgreSQL data and the `matplotlib`, `numpy`, and `pandas` packages. Pass `--version` to select a specific taxonomy version. `rq1/generate_depth_figure_options.py` reads the exported leaf statistics.

## RQ2 · Tool retrieval utility

Prepare the paired flat-list and taxonomy-guided input manifests locally.

```bash
python -m pip install -r rq2/requirements.txt
python rq2/run_taxonomy_comparison.py prepare \
  --mapping data/processed/mcp_atlas/taxonomy_mapping_corrected.csv
```

`rq2/run_gpt56_original.py` runs the original personalized-subtree condition. `rq2/run_gpt55_offline_replay.py` accepts a personalized subtree JSONL via `--personalized-subtrees`. `rq2/run_gpt56_unrelated_distractors.py` provides the dynamic distractor condition. Each model-backed run requires an API key and access to the populated PostgreSQL taxonomy through `--container` and `--taxonomy-version`. Once result JSONLs are available, use the paired scorer.

```bash
python rq2/run_taxonomy_comparison.py score \
  --baseline-results /path/to/baseline.jsonl \
  --taxonomy-results /path/to/taxonomy.jsonl
```
