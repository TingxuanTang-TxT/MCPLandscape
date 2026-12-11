CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS tools (
  id text PRIMARY KEY,
  name text NOT NULL DEFAULT '',
  function_signature text NOT NULL,
  description text NOT NULL,
  content_hash text NOT NULL,
  source_file text NOT NULL,
  server_name text,
  marketplace text,
  embedding vector(1536),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE tools ADD COLUMN IF NOT EXISTS marketplace text;
CREATE INDEX IF NOT EXISTS tools_content_hash_idx ON tools(content_hash);

CREATE TABLE IF NOT EXISTS excluded_tools (
  id text PRIMARY KEY,
  raw_record jsonb NOT NULL,
  reason text NOT NULL,
  source_file text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS taxonomy_versions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  name text NOT NULL UNIQUE,
  status text NOT NULL DEFAULT 'building',
  config jsonb NOT NULL,
  semantic_ranks jsonb NOT NULL DEFAULT '[]'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  completed_at timestamptz
);

CREATE TABLE IF NOT EXISTS taxonomy_nodes (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  version_id uuid NOT NULL REFERENCES taxonomy_versions(id) ON DELETE CASCADE,
  parent_id uuid REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
  category_key text NOT NULL,
  name text NOT NULL,
  definition text NOT NULL,
  depth integer NOT NULL,
  status text NOT NULL DEFAULT 'queued',
  splitting_dimension text,
  dimension_definition text,
  semantic_rank text,
  design jsonb,
  tool_count bigint NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE(version_id, parent_id, category_key)
);
CREATE INDEX IF NOT EXISTS taxonomy_nodes_status_idx ON taxonomy_nodes(version_id,status);

CREATE TABLE IF NOT EXISTS node_memberships (
  version_id uuid NOT NULL REFERENCES taxonomy_versions(id) ON DELETE CASCADE,
  node_id uuid NOT NULL REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
  tool_id text NOT NULL REFERENCES tools(id) ON DELETE CASCADE,
  PRIMARY KEY(node_id, tool_id)
);
CREATE INDEX IF NOT EXISTS node_memberships_tool_idx ON node_memberships(version_id,tool_id);

CREATE TABLE IF NOT EXISTS assignments (
  version_id uuid NOT NULL REFERENCES taxonomy_versions(id) ON DELETE CASCADE,
  parent_node_id uuid NOT NULL REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
  tool_id text NOT NULL REFERENCES tools(id) ON DELETE CASCADE,
  category_key text,
  confidence real NOT NULL DEFAULT 0,
  source text NOT NULL,
  reason text,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(parent_node_id, tool_id)
);
-- Classifier-only runs skip verified seed assignments when creating embedding
-- jobs.  The primary key begins with parent_node_id, so it cannot efficiently
-- support that version-and-tool lookup at large scale.
CREATE INDEX IF NOT EXISTS assignments_verified_reuse_lookup_idx
  ON assignments(version_id, tool_id)
  WHERE source = 'verified_reuse';

CREATE TABLE IF NOT EXISTS jobs (
  id bigserial PRIMARY KEY,
  version_id uuid REFERENCES taxonomy_versions(id) ON DELETE CASCADE,
  node_id uuid REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
  type text NOT NULL,
  status text NOT NULL DEFAULT 'queued',
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  batch_key text,
  attempt integer NOT NULL DEFAULT 0,
  max_attempts integer NOT NULL DEFAULT 5,
  leased_by text,
  lease_until timestamptz,
  available_at timestamptz NOT NULL DEFAULT now(),
  last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE jobs ALTER COLUMN version_id DROP NOT NULL;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS batch_key text;
ALTER TABLE jobs ADD COLUMN IF NOT EXISTS available_at timestamptz NOT NULL DEFAULT now();
CREATE INDEX IF NOT EXISTS jobs_claim_available_idx ON jobs(type,status,available_at,lease_until,id);
CREATE UNIQUE INDEX IF NOT EXISTS jobs_batch_key_idx ON jobs(batch_key) WHERE batch_key IS NOT NULL;

CREATE TABLE IF NOT EXISTS audit_events (
  id bigserial PRIMARY KEY,
  version_id uuid NOT NULL REFERENCES taxonomy_versions(id) ON DELETE CASCADE,
  node_id uuid REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
  agent text NOT NULL,
  event text NOT NULL,
  payload jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS taxonomy_drift_buffer (
  version_id uuid NOT NULL REFERENCES taxonomy_versions(id) ON DELETE CASCADE,
  node_id uuid NOT NULL REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
  tool_id text NOT NULL REFERENCES tools(id) ON DELETE CASCADE,
  reason text NOT NULL,
  confidence real,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(node_id,tool_id)
);
CREATE INDEX IF NOT EXISTS taxonomy_drift_version_tool_idx
  ON taxonomy_drift_buffer(version_id,tool_id);

CREATE TABLE IF NOT EXISTS taxonomy_data_quality_buffer (
  version_id uuid NOT NULL REFERENCES taxonomy_versions(id) ON DELETE CASCADE,
  tool_id text NOT NULL REFERENCES tools(id) ON DELETE CASCADE,
  reason text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(version_id,tool_id)
);

CREATE TABLE IF NOT EXISTS category_vectors (
  node_id uuid NOT NULL REFERENCES taxonomy_nodes(id) ON DELETE CASCADE,
  category_key text NOT NULL,
  embedding vector(1536) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY(node_id,category_key)
);

-- A frozen taxonomy can be routed directly to a terminal category.  These
-- vectors describe a complete root-to-leaf path (and, when available, a
-- centroid of trusted examples).  Keeping them separate from category_vectors
-- makes this optional fast path additive and safe to turn off.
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

-- A durable marker prevents the ordinary hierarchical workers from revisiting
-- a tool once the direct-leaf router has placed it at a terminal node.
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

CREATE TABLE IF NOT EXISTS api_usage (
  id bigserial PRIMARY KEY,
  version_id uuid REFERENCES taxonomy_versions(id) ON DELETE SET NULL,
  node_id uuid REFERENCES taxonomy_nodes(id) ON DELETE SET NULL,
  job_id bigint REFERENCES jobs(id) ON DELETE SET NULL,
  operation text NOT NULL,
  model text NOT NULL,
  prompt_tokens bigint NOT NULL DEFAULT 0,
  cached_prompt_tokens bigint NOT NULL DEFAULT 0,
  completion_tokens bigint NOT NULL DEFAULT 0,
  estimated_cost_usd numeric(18,9) NOT NULL DEFAULT 0,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS api_usage_version_idx ON api_usage(version_id);

-- Idempotent upgrades when a previously initialized Docker volume is reused.
ALTER TABLE taxonomy_versions ADD COLUMN IF NOT EXISTS semantic_ranks jsonb NOT NULL DEFAULT '[]'::jsonb;
ALTER TABLE taxonomy_nodes ADD COLUMN IF NOT EXISTS semantic_rank text;
ALTER TABLE tools ADD COLUMN IF NOT EXISTS name text NOT NULL DEFAULT '';
ALTER TABLE assignments ADD COLUMN IF NOT EXISTS reason text;
ALTER TABLE api_usage ALTER COLUMN estimated_cost_usd TYPE numeric(18,9);
