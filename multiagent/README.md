# Multiagent taxonomy construction

The role implementations are in [`src/mcp_taxonomy_platform/`](src/mcp_taxonomy_platform/). The Designer specifies a split, the Classifier assigns tools, and the Refiner revises splits with feedback from the MECE Validator. The Leaf Validator evaluates tool interchangeability within terminal categories.

Start with a tool-level JSONL containing `server_name`, `tool_name`, `description`, `signature`, and `return`. Use Docker Compose with PostgreSQL and pgvector.

```bash
cd multiagent
cp .env.example .env
# Set POSTGRES_PASSWORD and OPENAI_API_KEY in .env.
# Set worker counts for your machine before starting a run.
docker compose --profile tools build
./scripts/import_and_run.sh sample-run /absolute/path/to/tools.jsonl
./scripts/status.sh sample-run
```

Use `scripts/classifier_only.sh` for mapping into a frozen taxonomy. The local tests require Python 3.11 or newer and can run without an API key.

```bash
python -m pip install -e . pytest
pytest -q
```
