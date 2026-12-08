"""Build docs/index.html from runs/findings.json and runs/punchlists.json.

    python scripts/build_demo.py
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audit.checks import OWNERS, SCORED, TITLES, WHY  # noqa: E402

REPO = "kickoff-tracking-audit"
DASH = re.compile("[–—]")


def clean(s):
    s = re.sub(r"(\d)\s*[–—]\s*(\d)", r"\1 to \2", s or "")
    return DASH.sub(", ", s)


def scrub(o):
    if isinstance(o, str):
        return clean(o)
    if isinstance(o, list):
        return [scrub(x) for x in o]
    if isinstance(o, dict):
        return {k: scrub(v) for k, v in o.items()}
    return o


def unreach_note(bad):
    if not bad:
        return ""
    from collections import Counter
    c = Counter(s["reason"] for s in bad)
    say = {"bot check": "stopped at a bot check", "timeout": "timed out", "server error": "returned a server error"}
    parts = [f"{v} {say.get(k, k)}" for k, v in c.most_common()]
    return f"{len(bad)} more site{'s' if len(bad) != 1 else ''} could not be scored: " + ", ".join(parts) + "."


def main():
    f = json.loads((ROOT / "runs/findings.json").read_text())
    plp = ROOT / "runs/punchlists.json"
    pls = json.loads(plp.read_text()) if plp.exists() else {"lists": {}, "cost_usd": None, "dropped_items": 0}
    ok = [s for s in f["sites"] if s["reachable"]]
    bad = [s for s in f["sites"] if not s["reachable"]]
    sites = []
    for s in sorted(ok, key=lambda s: s["site_id"]):
        sites.append({"site_id": s["site_id"], "category": s["category"], "score": s["score"], "tier": s["tier"],
                      "checks": [{k: c[k] for k in ("id", "title", "status", "note", "scored")} for c in s["checks"]],
                      "punch": pls["lists"].get(s["site_id"])})
    n = len(ok)
    need = lambda cid: sum(1 for s in ok for c in s["checks"] if c["id"] == cid and c["status"] in ("warn", "fail"))
    top = sorted(SCORED, key=lambda c: -need(c))[:3]
    tiers = f["summary"]["tiers"]
    ready = tiers.get("Ready for kickoff", 0)
    med = f["summary"]["median_score"]
    gapped = sum(1 for s in ok if s["gaps"])
    headline = f"{gapped} of {n} sites had a tracking gap to fix or ask about before kickoff"
    t0 = top[0]
    takeaway = (f"The most common is <b>{TITLES[t0].lower()}</b>, on {need(t0)} of {n} sites. Median readiness is "
                f"<b>{med} / 100</b>, and {n - ready} sites scored under 80. Each site gets a punch list built only from what "
                "its own pages did.")
    date = max((json.loads(p.read_text()).get("started", "")[:10] for p in (ROOT / "runs/crawl").glob("*.json")), default="")
    lists = [v for v in pls["lists"].values() if isinstance(v, dict) and "items" in v]
    items = sum(len(v["items"]) for v in lists)
    plstats = [[str(len(lists)), "punch lists written"],
               [f"{items / len(lists):.1f}" if lists else "0", "items per list on average"],
               [str(pls.get("dropped_items", 0)), "items dropped for citing a check that passed or does not exist"],
               [f"${pls['cost_usd']:.2f}" if pls.get("cost_usd") is not None else "n/a", "model cost for all lists (Batches API)"]]
    pltext = ("Claude Opus 5.5 reads one site's checks (never its name or address) and writes 2 to 5 items, each "
              "citing the check it rests on, with an owner and a when: before kickoff, week 1, or ask in discovery. "
              "A code check then drops any item that cites a check that passed or does not exist, so every line on a "
              "punch list traces back to something the site's own pages did.")
    data = {
        "cap": f"{len(f['sites'])} public B2B SaaS websites, visited {date} as a first-time US visitor.",
        "tiercounts": tiers,
        "headline": headline, "takeaway": takeaway, "sites": sites,
        "unreachable": [s["site_id"] for s in bad],
        "unreach_note": unreach_note(bad),
        "top": [{"n": need(c), "title": TITLES[c], "why": WHY[c] + f" Needs work on {need(c)} of {n} sites."} for c in top],
        "checks": [{"id": c, "title": TITLES[c], "why": WHY[c], "owner": OWNERS[c], "scored": c in SCORED} for c in TITLES],
        "pltext": pltext, "plstats": plstats,
        "datanote": (f"Real public websites: {len(f['sites'])} B2B SaaS companies in 8 categories, picked by category, "
                     f"visited on {date} by headless Chromium from a GitHub Actions runner in the US, landing with a test "
                     "Google Ads click ID. Sites are numbered in a secret-keyed shuffle, so results can't be matched to the "
                     "input list. Cookie and consent behaviour is what a US visitor sees; EU visitors may get a stricter "
                     "banner. Punch lists are written by Claude Opus 5.5 from the checks alone. Nothing is synthetic."),
    }
    data = scrub(data)
    desc = clean(f"{headline}: a pre-kickoff tracking audit of {n} real B2B SaaS websites, with a punch list for each.")
    page = (ROOT / "docs/template.html").read_text()
    page = page.replace("/*DESC*/", desc).replace("/*DATA*/null", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out = ROOT / "docs/index.html"
    out.write_text(page)
    chrome = ROOT / "scripts/demo_chrome.py"
    if chrome.exists():
        subprocess.run([sys.executable, str(chrome), str(out), "--repo", REPO], check=True)
    print(f"wrote {out} ({headline})")


if __name__ == "__main__":
    main()
