from __future__ import annotations
from dataclasses import asdict, dataclass
import json
from pathlib import Path

@dataclass(frozen=True)
class Settings:
    fixed_taxonomy_path: str = "../taxonomy/mcp_server_two_layer_taxonomy.md"
    root_max_categories: int = 15
    min_tools_to_split: int = 100
    enforce_interchangeable_leaves: bool = True
    leaf_validation_sample_size: int = 200
    max_depth: int | None = None
    designer_sample_sizes_by_depth: tuple[int, ...] = (1000, 1000, 500, 200, 100, 50)
    pilot_sample_sizes_by_depth: tuple[int, ...] = (1000, 1000, 500, 200, 100, 50)
    classification_batch_size: int = 100
    classifier_retry_count: int = 2
    classifier_retry_batch_size: int = 20
    classifier_only_retry_count: int = 0
    classifier_only_batch_api: bool = True
    batch_poll_seconds: int = 30
    batch_timeout_seconds: int = 86400
    max_refinements: int = 3
    low_confidence_threshold: float = .55
    diagnostic_rate_threshold: float = .05
    pilot_estimated_failure_limit: int = 50
    post_classification_failure_rate: float = .03
    post_classification_failure_count: int = 30
    post_classification_max_refinements: int = 2
    post_classification_refiner_sample_size: int = 100
    post_classification_cluster_candidates: int = 1000
    parent_reroute_enabled: bool = True
    parent_reroute_batch_size: int = 20
    exclude_placeholder_descriptions: bool = True
    job_lease_seconds: int = 1800
    model: str = "gpt-5.6-luna"
    embedding_model: str = "text-embedding-3-small"
    embedding_batch_size: int = 256
    router_enabled: bool = True
    router_min_similarity: float = .55
    router_min_margin: float = .08
    category_prototype_weight: float = .50
    category_prototype_max_tools: int = 500
    classifier_taxonomy_cache_nodes: int = 256
    direct_leaf_router_enabled: bool = True
    direct_leaf_min_similarity: float = .50
    direct_leaf_min_margin: float = .025
    direct_leaf_batch_size: int = 256
    align_levels: bool = True
    alignment_sample_nodes: int = 2000
    alignment_prompt_dimensions: int = 256
    input_price_per_million: float = 0.20
    cached_input_price_per_million: float = 0.02
    output_price_per_million: float = 1.20
    embedding_input_price_per_million: float = 0.02
    api_base_url: str = "https://api.openai.com/v1"

    @classmethod
    def load(cls, path: str | Path | None) -> "Settings":
        data = json.loads(Path(path).read_text()) if path else {}
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown: raise ValueError(f"Unknown settings: {sorted(unknown)}")
        for key in ("designer_sample_sizes_by_depth", "pilot_sample_sizes_by_depth"):
            if key in data:
                data[key] = tuple(data[key])
        value = cls(**data)
        if not 2 <= value.root_max_categories <= 15:
            raise ValueError("root_max_categories must be between 2 and 15")
        if value.max_depth is not None and value.max_depth < 1:
            raise ValueError("max_depth must be null or a positive integer")
        if value.leaf_validation_sample_size < 2:
            raise ValueError("leaf_validation_sample_size must be at least 2")
        if value.classification_batch_size < 1:
            raise ValueError("classification_batch_size must be positive")
        if value.classifier_retry_count < 0:
            raise ValueError("classifier_retry_count must be non-negative")
        if value.classifier_only_retry_count < 0:
            raise ValueError("classifier_only_retry_count must be non-negative")
        if value.classifier_retry_batch_size < 1:
            raise ValueError("classifier_retry_batch_size must be positive")
        if value.batch_poll_seconds < 1 or value.batch_timeout_seconds < value.batch_poll_seconds:
            raise ValueError("Batch polling and timeout settings are invalid")
        if value.embedding_batch_size < 1:
            raise ValueError("embedding_batch_size must be >= 1")
        if not value.designer_sample_sizes_by_depth or any(size < 1 for size in value.designer_sample_sizes_by_depth):
            raise ValueError("designer_sample_sizes_by_depth must contain positive integers")
        if not value.pilot_sample_sizes_by_depth or any(size < 1 for size in value.pilot_sample_sizes_by_depth):
            raise ValueError("pilot_sample_sizes_by_depth must contain positive integers")
        if not 0 <= value.router_min_similarity <= 1 or not 0 <= value.router_min_margin <= 1:
            raise ValueError("router thresholds must be between 0 and 1")
        if not 0 <= value.category_prototype_weight <= 1:
            raise ValueError("category_prototype_weight must be between 0 and 1")
        if value.category_prototype_max_tools < 1:
            raise ValueError("category_prototype_max_tools must be positive")
        if value.classifier_taxonomy_cache_nodes < 1:
            raise ValueError("classifier_taxonomy_cache_nodes must be positive")
        if not 0 <= value.direct_leaf_min_similarity <= 1 or not 0 <= value.direct_leaf_min_margin <= 1:
            raise ValueError("direct-leaf router thresholds must be between 0 and 1")
        if value.direct_leaf_batch_size < 1:
            raise ValueError("direct_leaf_batch_size must be positive")
        if value.alignment_sample_nodes < 1 or value.alignment_prompt_dimensions < 1:
            raise ValueError("alignment sample limits must be positive")
        if not 0 <= value.diagnostic_rate_threshold <= 1:
            raise ValueError("diagnostic_rate_threshold must be between 0 and 1")
        if value.pilot_estimated_failure_limit < 1:
            raise ValueError("pilot_estimated_failure_limit must be positive")
        if not 0 <= value.post_classification_failure_rate <= 1:
            raise ValueError("post_classification_failure_rate must be between 0 and 1")
        if value.post_classification_failure_count < 1:
            raise ValueError("post_classification_failure_count must be positive")
        if value.post_classification_max_refinements < 0:
            raise ValueError("post_classification_max_refinements must be non-negative")
        if value.post_classification_refiner_sample_size < 1:
            raise ValueError("post_classification_refiner_sample_size must be positive")
        if value.post_classification_cluster_candidates < value.post_classification_refiner_sample_size:
            raise ValueError("post_classification_cluster_candidates must cover the refiner sample")
        if value.parent_reroute_batch_size < 1:
            raise ValueError("parent_reroute_batch_size must be positive")
        prices = (
            value.input_price_per_million,
            value.cached_input_price_per_million,
            value.output_price_per_million,
            value.embedding_input_price_per_million,
        )
        if any(price < 0 for price in prices):
            raise ValueError("API prices must be non-negative")
        return value

    def designer_sample_size(self, depth: int) -> int:
        index = min(max(0, depth), len(self.designer_sample_sizes_by_depth) - 1)
        return self.designer_sample_sizes_by_depth[index]

    def pilot_sample_size(self, depth: int) -> int:
        index = min(max(0, depth), len(self.pilot_sample_sizes_by_depth) - 1)
        return self.pilot_sample_sizes_by_depth[index]

    def as_dict(self): return asdict(self)
