-- Additive, low-lock migration for a live taxonomy run.  Do not use the full
-- schema file here: it includes historical ALTER TABLE compatibility clauses
-- that require an exclusive lock on the busy jobs table.
CREATE TABLE IF NOT EXISTS leaf_vectors (
  version_id uuid NOT NULL REFERENCES taxonomy_versions(id) ON DELETE CASCADE,
  leaf_node_id uuid NOT NULL REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
  vector_kind text NOT NULL CHECK (vector_kind IN ('definition','prototype')),
  embedding vector(1536) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(version_id,leaf_node_id,vector_kind)
);

CREATE INDEX IF NOT EXISTS leaf_vectors_definition_hnsw_idx
  ON leaf_vectors USING hnsw (embedding vector_cosine_ops)
  WHERE vector_kind='definition';
CREATE INDEX IF NOT EXISTS leaf_vectors_prototype_hnsw_idx
  ON leaf_vectors USING hnsw (embedding vector_cosine_ops)
  WHERE vector_kind='prototype';

CREATE TABLE IF NOT EXISTS direct_leaf_routes (
  version_id uuid NOT NULL REFERENCES taxonomy_versions(id) ON DELETE CASCADE,
  tool_id text NOT NULL REFERENCES tools(id) ON DELETE CASCADE,
  leaf_node_id uuid NOT NULL REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
  similarity real NOT NULL,
  margin real NOT NULL,
  vector_kind text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(version_id,tool_id)
);
CREATE INDEX IF NOT EXISTS direct_leaf_routes_leaf_idx
  ON direct_leaf_routes(version_id,leaf_node_id);
