from __future__ import annotations

import json
import os
import random
import threading
import time
import uuid
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


@dataclass
class Usage:
    operation: str
    model: str
    prompt_tokens: int = 0
    cached_prompt_tokens: int = 0
    completion_tokens: int = 0
    batch_discount: bool = False


class LLM:
    """Small API client with stable prompt-cache keys and per-job usage accounting."""

    def __init__(self, base_url: str, model: str, embedding_model: str,
                 use_classifier_batch_api: bool = False,
                 batch_poll_seconds: int = 30,
                 batch_timeout_seconds: int = 86400):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.embedding_model = embedding_model
        self.use_classifier_batch_api = use_classifier_batch_api
        self.batch_poll_seconds = batch_poll_seconds
        self.batch_timeout_seconds = batch_timeout_seconds
        # A stalled gateway must not pin a worker (and its database
        # transaction) for the historical ten-minute urlopen default.
        self.request_timeout_seconds = int(
            os.environ.get("TAXONOMY_API_TIMEOUT_SECONDS", "90")
        )
        self.key = os.environ.get("OPENAI_API_KEY") or os.environ.get("TAXONOMY_API_KEY")
        if not self.key:
            raise RuntimeError("OPENAI_API_KEY is required")
        self._usage: list[Usage] = []
        self._usage_lock = threading.Lock()

    def _record_usage(self, result: dict, body: dict, operation: str,
                      batch_discount: bool = False) -> None:
        usage = result.get("usage") or {}
        details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
        with self._usage_lock:
            self._usage.append(Usage(
                operation=operation,
                model=body.get("model", self.model),
                prompt_tokens=int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0),
                cached_prompt_tokens=int(details.get("cached_tokens") or usage.get("cached_input_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or usage.get("output_tokens") or 0),
                batch_discount=batch_discount,
            ))

    def _request(self, method: str, endpoint: str, body: dict | None = None,
                 content_type: str = "application/json", raw: bytes | None = None) -> dict:
        data = raw if raw is not None else (json.dumps(body, ensure_ascii=False).encode() if body is not None else None)
        request = Request(
            self.base_url + endpoint,
            data=data,
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": content_type},
            method=method,
        )
        with urlopen(request, timeout=self.request_timeout_seconds) as response:
            return json.loads(response.read())

    def _post(self, endpoint: str, body: dict, operation: str) -> dict:
        request = Request(
            self.base_url + endpoint,
            data=json.dumps(body, ensure_ascii=False).encode(),
            headers={"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
            method="POST",
        )
        for attempt in range(5):
            try:
                with urlopen(request, timeout=self.request_timeout_seconds) as response:
                    result = json.loads(response.read())
                self._record_usage(result, body, operation)
                return result
            except HTTPError as exc:
                detail = exc.read().decode("utf-8", "replace")[:2000]
                if 400 <= exc.code < 500 and exc.code not in {408, 409, 429}:
                    raise RuntimeError(f"API HTTP {exc.code}: {detail}") from exc
                error: Exception = RuntimeError(f"API HTTP {exc.code}: {detail}")
            except (URLError, TimeoutError, OSError, KeyError, json.JSONDecodeError) as exc:
                error = exc
            if attempt == 4:
                raise RuntimeError(f"API request failed after 5 attempts: {error}") from error
            time.sleep(min(2 ** attempt + random.random(), 20))
        raise AssertionError("unreachable")

    def json(self, system: str, payload: dict, operation: str) -> dict:
        # Some OpenAI-compatible gateways enforce this requirement literally
        # (and case-sensitively) when response_format=json_object is enabled.
        json_instruction = "Respond with exactly one valid json object and no additional text."
        body = {
            "model": self.model,
            "messages": [
                {"role": "developer", "content": f"{system}\n{json_instruction}"},
                {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
            ],
            "response_format": {"type": "json_object"},
            "prompt_cache_key": f"mcp-taxonomy-platform:{self.model}:{operation}",
        }
        result = self._post("/chat/completions", body, operation)
        content = result["choices"][0]["message"]["content"]
        return json.loads(content if isinstance(content, str) else json.dumps(content))

    def cached_json(self, system: str, stable_payload: dict, dynamic_payload: dict,
                    operation: str, use_batch: bool = False) -> dict:
        """Keep node design before an explicit cache boundary and tools after it."""
        instruction = "Respond with exactly one valid json object and no additional text."
        stable = f"{system}\n{instruction}\nStable taxonomy context:\n" + json.dumps(
            stable_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )
        body = {
            "model": self.model,
            "messages": [
                {"role": "developer", "content": [{
                    "type": "text",
                    "text": stable,
                    "prompt_cache_breakpoint": {"mode": "explicit"},
                }]},
                {"role": "user", "content": json.dumps(
                    dynamic_payload, ensure_ascii=False, separators=(",", ":")
                )},
            ],
            "response_format": {"type": "json_object"},
            "reasoning_effort": "none",
            "verbosity": "low",
            "max_completion_tokens": 4096,
            "prompt_cache_options": {"mode": "explicit"},
            "prompt_cache_key": f"mcp-taxonomy-platform:{self.model}:{operation}",
        }
        result = self._batch_chat(body, operation) if use_batch else self._post(
            "/chat/completions", body, operation
        )
        content = result["choices"][0]["message"]["content"]
        return json.loads(content if isinstance(content, str) else json.dumps(content))

    def _batch_chat(self, body: dict, operation: str) -> dict:
        """Execute one classifier request through the discounted asynchronous Batch API."""
        custom_id = f"taxonomy-{uuid.uuid4().hex}"
        line = json.dumps({
            "custom_id": custom_id, "method": "POST", "url": "/v1/chat/completions", "body": body,
        }, ensure_ascii=False).encode() + b"\n"
        boundary = f"----mcp-taxonomy-{uuid.uuid4().hex}"
        multipart = (
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"purpose\"\r\n\r\nbatch\r\n"
            f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"classifier.jsonl\"\r\n"
            "Content-Type: application/jsonl\r\n\r\n"
        ).encode() + line + f"\r\n--{boundary}--\r\n".encode()
        uploaded = self._request(
            "POST", "/files", content_type=f"multipart/form-data; boundary={boundary}", raw=multipart
        )
        batch = self._request("POST", "/batches", {
            "input_file_id": uploaded["id"],
            "endpoint": "/v1/chat/completions",
            "completion_window": "24h",
            "metadata": {"operation": operation},
        })
        deadline = time.monotonic() + self.batch_timeout_seconds
        while batch.get("status") not in {"completed", "failed", "expired", "cancelled"}:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Batch {batch['id']} did not complete before timeout")
            time.sleep(self.batch_poll_seconds)
            batch = self._request("GET", f"/batches/{batch['id']}")
        if batch.get("status") != "completed" or not batch.get("output_file_id"):
            raise RuntimeError(f"Batch {batch.get('id')} ended with status {batch.get('status')}: {batch.get('errors')}")
        output = self._request("GET", f"/files/{batch['output_file_id']}/content")
        # JSON endpoints are decoded by _request; file content can be returned as
        # one JSON object when the batch contains exactly one request.
        record = output if "response" in output else json.loads(str(output).splitlines()[0])
        response = record.get("response") or {}
        if int(response.get("status_code") or 0) >= 400:
            raise RuntimeError(f"Batch classifier request failed: {response}")
        result = response.get("body") or {}
        self._record_usage(result, body, operation, batch_discount=True)
        return result

    def embed(self, texts: list[str], operation: str = "embedding") -> list[list[float]]:
        if not texts:
            return []
        result = self._post("/embeddings", {"model": self.embedding_model, "input": texts}, operation)
        return [item["embedding"] for item in sorted(result["data"], key=lambda item: item["index"])]

    def drain_usage(self) -> list[Usage]:
        with self._usage_lock:
            result, self._usage = self._usage, []
            return result
