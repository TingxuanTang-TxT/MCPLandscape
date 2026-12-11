"""Per-worker cache for immutable classifier-only taxonomy data.

Classifier workers repeatedly visit the same frozen taxonomy nodes.  Keeping
node designs and category vectors in process memory avoids making PostgreSQL
re-read a static taxonomy for every 100-tool classification batch.
"""

from __future__ import annotations

from collections import OrderedDict

import numpy as np


def _float32_vector(value) -> np.ndarray:
    """Normalize pgvector and ordinary sequence results into a NumPy vector."""
    if hasattr(value, "to_numpy"):
        value = value.to_numpy()
    elif hasattr(value, "to_list"):
        value = value.to_list()
    return np.asarray(value, dtype=np.float32)


class ClassifierTaxonomyCache:
    """Bounded, per-process cache keyed by taxonomy version and node."""

    def __init__(self, node_capacity: int = 256):
        if node_capacity < 1:
            raise ValueError("node_capacity must be positive")
        self.node_capacity = node_capacity
        self._run_modes: dict[str, str] = {}
        self._designs: OrderedDict[tuple[str, str], dict] = OrderedDict()
        self._vectors: OrderedDict[tuple[str, str], tuple[tuple[str, ...], np.ndarray] | None] = OrderedDict()

    def run_mode(self, conn, version_id) -> str:
        key = str(version_id)
        cached = self._run_modes.get(key)
        if cached is not None:
            return cached
        row = conn.execute(
            "SELECT config->>'run_mode' AS mode FROM taxonomy_versions WHERE id=%s",
            (version_id,),
        ).fetchone()
        mode = str(row["mode"] or "build") if row else "build"
        self._run_modes[key] = mode
        return mode

    def design(self, conn, version_id, node_id) -> dict:
        key = (str(version_id), str(node_id))
        cached = self._designs.get(key)
        if cached is not None:
            self._designs.move_to_end(key)
            return cached
        row = conn.execute(
            "SELECT design FROM taxonomy_nodes WHERE id=%s", (node_id,)
        ).fetchone()
        if not row or not row["design"]:
            raise ValueError(f"taxonomy node {node_id} has no classifier design")
        value = dict(row["design"])
        self._put(self._designs, key, value)
        return value

    def category_vectors(self, conn, version_id, node_id) -> tuple[tuple[str, ...], np.ndarray] | None:
        key = (str(version_id), str(node_id))
        if key in self._vectors:
            self._vectors.move_to_end(key)
            return self._vectors[key]
        rows = conn.execute(
            "SELECT category_key,embedding FROM category_vectors WHERE node_id=%s ORDER BY category_key",
            (node_id,),
        ).fetchall()
        if len(rows) < 2:
            value = None
        else:
            names = tuple(str(row["category_key"]) for row in rows)
            matrix = np.asarray([_float32_vector(row["embedding"]) for row in rows], dtype=np.float32)
            if matrix.ndim != 2 or matrix.shape[0] < 2:
                value = None
            else:
                norms = np.linalg.norm(matrix, axis=1, keepdims=True)
                value = (names, matrix / np.maximum(norms, 1e-12))
        self._put(self._vectors, key, value)
        return value

    def _put(self, cache: OrderedDict, key, value) -> None:
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > self.node_capacity:
            cache.popitem(last=False)
