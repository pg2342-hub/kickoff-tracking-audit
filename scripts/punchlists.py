"""Write each site's kickoff punch list from its findings, then check every item is grounded.

    python scripts/punchlists.py        # runs/punchlists.json (reused when the prompt is unchanged)

One request per reachable site, all through the Message Batches API, with the playbook in a
cached system prompt. The model sees only that site's checks, never its domain. A code check
then drops any item that cites a check that does not exist or that passed.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runs/punchlists.json"
MODEL, EFFORT = "claude-opus-5-5", "low"
PRICE_IN, PRICE_OUT, PRICE_CACHE_READ, PRICE_CACHE_WRITE = 4.0, 20.0, 0.20, 5.0  # $/M list
BATCH_DISCOUNT = 0.5
OWNERS = ["customer web team", "customer marketing ops", "customer web team + legal", "onboarding lead"]
WHEN = ["before kickoff", "week 1", "ask in discovery"]

SYSTEM = """You prepare the onboarding lead of a B2B attribution platform for a new customer's kickoff call.

The platform joins website sessions, ad clicks, form fills and CRM deals into account journeys. Onboarding goes: install the tracking script, connect ad platforms and the CRM or marketing automation tool, check the data, then train the team. The first attribution report is only trusted if sessions carry their real source, ad click IDs survive to the form, and form fills can be joined to the session that came before them.

You get the results of an automated check of the customer's public website, run as a first-time US visitor. Each check has an id, a status (pass, warn, fail, unknown, info), evidence and a note.

Write the punch list the onboarding lead would send before kickoff:
- 2 to 5 items, most damaging to attribution first. Only items that rest on a check with status warn, fail, unknown or info. Each item cites the check ids it rests on.
- Each item is one plain sentence a marketing ops person can act on, says who owns it, and when: before kickoff, week 1, or ask in discovery (for things the website alone can't settle).
- Then 2 or 3 discovery questions the website can't answer and that would change the setup.
- Then a one-sentence summary of how ready the site is.
Do not invent tools or facts that are not in the evidence. Do not pad: if the site is in good shape, say so with fewer items."""


def schema():
    return {
        "type": "object", "additionalProperties": False,
        "required": ["items", "questions", "summary"],
        "properties": {
            "items": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["checks", "action", "owner", "when"],
                "properties": {
                    "checks": {"type": "array", "items": {"type": "string"}},
                    "action": {"type": "string"},
                    "owner": {"type": "string", "enum": OWNERS},
                    "when": {"type": "string", "enum": WHEN},
                }}},
            "questions": {"type": "array", "items": {"type": "string"}},
            "summary": {"type": "string"},
        },
    }


def site_text(a):
    rows = [{"id": c["id"], "title": c["title"], "status": c["status"], "evidence": c["evidence"], "note": c["note"]}
            for c in a["checks"] if c["id"] != "server_side"]  # client-side tagging is the norm, not a finding
    return (f"Site category: {a['category']}\nReadiness score: {a['score']} / 100 ({a['tier']})\n\n"
            f"Checks:\n{json.dumps(rows, indent=1)}\n\nWrite the punch list.")


def prompt_hash():
    return hashlib.sha256((SYSTEM + json.dumps(schema()) + MODEL + EFFORT).encode()).hexdigest()[:12]


def inputs_hash(sites):
    return hashlib.sha256("".join(site_text(a) for a in sites).encode()).hexdigest()[:12]


def grounded(a, pl):
    """Keep items whose cited checks exist and did not pass. Returns (kept, dropped)."""
    status = {c["id"]: c["status"] for c in a["checks"]}
    kept, dropped = [], []
    for it in pl.get("items", []):
        ok = it["checks"] and all(c in status and status[c] != "pass" for c in it["checks"])
        (kept if ok else dropped).append(it)
    return kept, dropped


def run(sites):
    import anthropic
    from anthropic.types.message_create_params import MessageCreateParamsNonStreaming
    from anthropic.types.messages.batch_create_params import Request
    client = anthropic.Anthropic()
    reqs = [Request(custom_id=a["site_id"], params=MessageCreateParamsNonStreaming(
        model=MODEL, max_tokens=3000,
        system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
        output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": schema()}},
        messages=[{"role": "user", "content": site_text(a)}])) for a in sites]
    b = client.messages.batches.create(requests=reqs)
    print(f"batch {b.id}: {len(reqs)} requests", flush=True)
    while client.messages.batches.retrieve(b.id).processing_status != "ended":
        time.sleep(30)
    out = {}
    usage = dict.fromkeys(["input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"], 0)
    for r in client.messages.batches.results(b.id):
        if r.result.type != "succeeded":
            out[r.custom_id] = {"error": r.result.type}
            continue
        msg = r.result.message
        for k in usage:
            usage[k] += getattr(msg.usage, k, 0) or 0
        text = next((x.text for x in msg.content if x.type == "text"), "")
        try:
            out[r.custom_id] = json.loads(text)
        except json.JSONDecodeError:
            out[r.custom_id] = {"error": "bad json"}
    cost = BATCH_DISCOUNT * (usage["input_tokens"] * PRICE_IN + usage["output_tokens"] * PRICE_OUT
                             + usage["cache_read_input_tokens"] * PRICE_CACHE_READ
                             + usage["cache_creation_input_tokens"] * PRICE_CACHE_WRITE) / 1e6
    return out, usage, round(cost, 4)


def main():
    f = json.loads((ROOT / "runs/findings.json").read_text())
    sites = [a for a in f["sites"] if a["reachable"]]
    h = prompt_hash()
    if OUT.exists() and json.loads(OUT.read_text()).get("prompt") == h:
        prev = json.loads(OUT.read_text())
        if prev.get("inputs") == inputs_hash(sites):
            print(f"reusing punch lists (prompt {h})")
            return
    raw, usage, cost = run(sites)
    lists, dropped_total = {}, 0
    for a in sites:
        pl = raw.get(a["site_id"], {})
        if "error" in pl:
            lists[a["site_id"]] = pl
            continue
        kept, dropped = grounded(a, pl)
        dropped_total += len(dropped)
        lists[a["site_id"]] = {**pl, "items": kept, "dropped": dropped}
    OUT.write_text(json.dumps({"prompt": h, "inputs": inputs_hash(sites), "model": MODEL, "effort": EFFORT, "usage": usage, "cost_usd": cost,
                               "dropped_items": dropped_total, "raw": raw, "lists": lists}, indent=1))
    print(f"{len(lists)} punch lists, ${cost:.2f}, {dropped_total} ungrounded items dropped")


if __name__ == "__main__":
    main()
