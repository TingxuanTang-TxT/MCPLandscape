"""Companion RQ1 summary for a released taxonomy JSON or ZIP (no database needed)."""
import argparse
import csv
import json
import zipfile
from pathlib import Path

def read_root(path):
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as z:
            return json.load(z.open("taxonomy.json"))["root"]
    return json.loads(path.read_text())["root"]

def leaves(node):
    children = node.get("children") or []
    if not children:
        yield node
    for child in children:
        yield from leaves(child)

def summarize(root):
    rows = []
    for domain in root["children"]:
        terminal = list(leaves(domain))
        counts = [int(n.get("tool_count", 0)) for n in terminal]
        n = sum(counts)
        rows.append({"domain": domain["name"], "leaf_nodes": len(terminal), "leaf_tools": n,
                     "top5_share": sum(sorted(counts, reverse=True)[:5])/n if n else 0,
                     "weighted_depth": sum(int(t.get("tool_count",0))*int(t.get("depth",0)) for t in terminal)/n if n else 0})
    grand = sum(r["leaf_tools"] for r in rows)
    for row in rows:
        row["tool_share"] = row["leaf_tools"]/grand if grand else 0
    return sorted(rows, key=lambda r: -r["leaf_tools"])

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--taxonomy", type=Path, default=Path(__file__).resolve().parents[1] / "taxonomy" / "taxonomy.json")
    p.add_argument("--output", type=Path, default=Path("rq1_summary.csv"))
    a = p.parse_args()
    rows = summarize(read_root(a.taxonomy))
    with a.output.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader(); w.writerows(rows)
    print(f"Wrote {len(rows)} domain rows to {a.output}")
