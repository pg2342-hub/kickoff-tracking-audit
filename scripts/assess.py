"""Score every crawled site: runs/crawl/*.json -> runs/findings.json

    python scripts/assess.py
"""
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audit.checks import SCORED, TITLES, assess  # noqa: E402


def salt():
    """Site numbers come from a secret-keyed shuffle, so the public results can't be matched to the site list."""
    key = os.environ.get("ID_SALT") or os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        sys.exit("set ID_SALT (any secret string) so site numbers can't be matched to data/sites.json")
    return hashlib.sha256(("kickoff-tracking-audit:" + key).encode()).hexdigest()


def main():
    sites = json.loads((ROOT / "data/sites.json").read_text())["sites"]
    k = salt()
    order = sorted(sites, key=lambda s: hashlib.sha256((k + s[0]).encode()).hexdigest())
    out = []
    for i, (domain, cat) in enumerate(order, 1):
        p = ROOT / "runs/crawl" / f"{domain}.json"
        if not p.exists():
            continue
        a = assess(json.loads(p.read_text()))
        a.pop("domain")  # results are published; the site list stays an input only
        a["site_id"] = f"S{i:02d}"
        a["category"] = cat
        out.append(a)
    out.sort(key=lambda a: a["site_id"])
    ok = [a for a in out if a["reachable"]]
    tally = {}
    for cid in list(TITLES):
        c = Counter(next((x["status"] for x in a["checks"] if x["id"] == cid), "unknown") for a in ok)
        tally[cid] = dict(c)
    summary = {"sites": len(out), "reachable": len(ok),
               "tiers": dict(Counter(a["tier"] for a in ok)),
               "median_score": sorted(a["score"] for a in ok)[len(ok) // 2] if ok else None,
               "checks": tally, "scored": SCORED, "titles": TITLES}
    (ROOT / "runs/findings.json").write_text(json.dumps({"summary": summary, "sites": out}, indent=1))
    print(json.dumps(summary["tiers"]), "median", summary["median_score"], "reachable", len(ok), "/", len(out))
    for cid, c in tally.items():
        print(f"  {cid:15} {c}")


if __name__ == "__main__":
    main()
