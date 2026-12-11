FROM python:3.11-slim
WORKDIR /app
COPY multiagent/pyproject.toml multiagent/README.md multiagent/config.example.json ./
COPY multiagent/src ./src
COPY multiagent/db ./db
COPY multiagent/experiments ./experiments
COPY taxonomy/mcp_server_two_layer_taxonomy.md /taxonomy/mcp_server_two_layer_taxonomy.md
RUN pip install --no-cache-dir .
CMD ["taxonomy-platform", "control-pool"]
