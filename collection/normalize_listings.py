"""Companion utility: normalize and deduplicate exported marketplace JSONL listings.

This does not scrape marketplaces or claim to reproduce the historical crawl.
Each input record must have repository_url (or repo_url/url) and may have marketplace.
"""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit
from collections import defaultdict

def repo_key(value: str) -> str | None:
    u = urlsplit(value.strip())
    if u.hostname not in {"github.com", "www.github.com"}:
        return None
    bits = u.path.strip("/").split("/")
    if len(bits) < 2 or not all(bits[:2]):
        return None
    return f"{bits[0]}/{bits[1].removesuffix('.git')}".lower()

def normalize(paths):
    grouped = defaultdict(list)
    raw = rejected = 0
    for path in paths:
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            raw += 1
            item = json.loads(line)
            key = repo_key(str(item.get("repository_url") or item.get("repo_url") or item.get("url") or ""))
            if key is None:
                rejected += 1
                continue
            grouped[key].append(item)
    return [{"repository_key": k, "repository_url": f"https://github.com/{k}", "listings": records}
            for k, records in sorted(grouped.items())], {"raw": raw, "non_github_or_invalid": rejected, "unique_keys": len(grouped)}

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("inputs", nargs="+", type=Path)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    rows, stats = normalize(a.inputs)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False)+"\n")
    print(json.dumps(stats))
if __name__ == "__main__":
    main()
