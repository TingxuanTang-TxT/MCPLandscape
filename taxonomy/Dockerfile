FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY config.example.json ./
COPY mcp_server_two_layer_taxonomy.md ./
COPY src ./src
COPY db ./db
RUN pip install --no-cache-dir .
CMD ["taxonomy-platform", "control-pool"]
