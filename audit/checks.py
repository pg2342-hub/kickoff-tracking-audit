"""Turn one site's raw crawl into kickoff checks.

Each check has an id, a status (pass, warn, fail, info, unknown), the evidence it rests on
(vendors, cookies, field names, link counts) and who would fix it. Scored checks feed the
readiness score; info checks only shape the kickoff conversation.
"""
from collections import defaultdict
from urllib.parse import urlparse, parse_qs

from audit.signatures import COOKIE_RULES, HIDDEN_FIELD_RE, classify_url, first_party_collect, ga_consent_mode, self_vendor

POINTS = {"pass": 2, "warn": 1, "fail": 0}
SCORED = ["tag_manager", "linkedin", "google_ads", "consent", "consent_mode", "demo_form", "source_capture", "internal_utms"]
TITLES = {
    "tag_manager": "Install path for the tracking script",
    "linkedin": "LinkedIn Insight tag",
    "google_ads": "Google Ads click capture",
    "consent": "Ad tags held back by the cookie banner",
    "consent_mode": "Google consent mode",
    "demo_form": "Demo form found and readable",
    "source_capture": "Form keeps the visitor's source",
    "internal_utms": "No UTM tags on internal links",
    "server_side": "Server-side tagging",
    "existing_tools": "Attribution or visitor-ID tools already live",
    "map": "Marketing automation and CRM path",
}
OWNERS = {
    "tag_manager": "customer web team", "linkedin": "customer marketing ops", "google_ads": "customer marketing ops",
    "consent": "customer web team + legal", "consent_mode": "customer web team", "demo_form": "customer marketing ops",
    "source_capture": "customer marketing ops", "internal_utms": "customer web team", "server_side": "customer web team",
    "existing_tools": "onboarding lead", "map": "onboarding lead",
}
TIERS = [(80, "Ready for kickoff"), (55, "Fix first"), (0, "Web team first")]


def vendors_by_phase(reqs, site_domain):
    out = defaultdict(set)
    cm = []
    fp = False
    for r in reqs:
        for v, g in classify_url(r["url"]):
            if not self_vendor(v, site_domain):
                out[r["phase"]].add((v, g))
        if "google-analytics.com" in r["url"] or "/g/collect" in r["url"]:
            m = r.get("consent_mode")
            if m is None:
                m = ga_consent_mode(r["url"])
            if m is not None:
                cm.append(m)
        if first_party_collect(r["url"], site_domain):
            fp = True
    return out, cm, fp


def check(cid, status, evidence, note):
    return {"id": cid, "title": TITLES[cid], "status": status, "evidence": evidence, "note": note,
            "owner": OWNERS[cid], "scored": cid in SCORED}


def assess(rec):
    site = urlparse(rec.get("final_url") or "https://" + rec["domain"]).netloc.lower().removeprefix("www.") or rec["domain"]
    if rec.get("blocked") or (rec.get("status") or 0) >= 400 or (not rec.get("requests") and rec.get("error")):
        why = "timeout" if "Timeout" in (rec.get("error") or "") else (
            "server error" if (rec.get("status") or 0) >= 500 else "bot check")
        return {"domain": rec["domain"], "reachable": False, "reason": why, "checks": []}
    by_phase, cm, fp = vendors_by_phase(rec.get("requests", []), site)
    before = by_phase["before_consent"]
    every = set().union(*by_phase.values()) if by_phase else set()
    after_accept = by_phase["after_accept"] - before
    names = lambda grp, pool: sorted({v for v, g in pool if g == grp})
    vend = {v for v, _ in every}
    cookies = set(rec.get("cookies_before", [])) | set(rec.get("cookies_after", [])) | set(rec.get("cookies_demo", []))
    has_cookie = lambda pfx: any(c.startswith(pfx) for c in cookies)
    checks = []

    # 1 install path
    tm = names("tag_manager", every)
    checks.append(check("tag_manager", "pass" if tm else "warn", tm,
                        f"Script can go in through {tm[0]} without a code release." if tm else
                        "No tag manager fired, so the tracking script needs a code change to the site template."))

    # 2 LinkedIn
    li = "LinkedIn Insight" in vend
    checks.append(check("linkedin", "pass" if li else "warn", ["LinkedIn Insight"] if li else [],
                        "LinkedIn Insight fires, so LinkedIn ad clicks can be joined to site sessions." if li else
                        "No LinkedIn Insight tag fired. If the team runs LinkedIn ads, clicks arrive with no LinkedIn click ID to join on."))

    # 3 Google Ads: the visit lands with a test gclid; does it reach the _gcl_aw cookie?
    ga = "Google Ads" in vend
    kept = bool(rec.get("gclid_cookie"))
    if not ga:
        checks.append(check("google_ads", "info", [], "No Google Ads tag fired. Fine if the team buys no search ads; ask in discovery."))
    elif kept:
        checks.append(check("google_ads", "pass", ["Google Ads", "test gclid stored in _gcl_aw"],
                            "Landing with a test gclid stored it in the _gcl_aw cookie, so paid search clicks keep their ID."))
    else:
        checks.append(check("google_ads", "warn", ["Google Ads"],
                            "Google Ads tag fires, but a test gclid on the landing URL was not stored in a _gcl_aw cookie "
                            "(it may wait for consent, or the conversion linker is off)."))

    # 4 consent, as a US visitor sees it
    cmp_ = names("consent", every)
    banner = rec.get("banner") or ""
    clicked = bool(rec.get("accept_clicked"))
    ads_before = names("ads", before)
    ads_only_after = names("ads", after_accept)
    ev = cmp_ + ([f"before consent: {', '.join(ads_before)}"] if ads_before else []) + \
        ([f"after accept only: {', '.join(ads_only_after)}"] if ads_only_after else [])
    if ads_only_after and ads_before:
        st, note = "warn", (f"Partial opt-in: {', '.join(ads_only_after)} fired only after the accept click. "
                            "Sessions from visitors who never click carry no click ID from those channels.")
    elif ads_only_after:
        st, note = "warn", (f"Opt-in: {', '.join(ads_only_after)} fired only after the accept click. Expect a share of "
                            "sessions with no ad click IDs; agree on the gap before judging attribution numbers.")
    elif (cmp_ or banner) and not clicked and not ads_before:
        st, note = "unknown", "A consent banner showed, but its accept button could not be clicked, so gating could not be tested."
    elif not cmp_ and not banner:
        st, note = "info", "No consent banner for a US visitor. Ask how EU visitors are handled before data flows."
    elif ads_before:
        st, note = "info", (f"Opt-out for US visitors: {', '.join(ads_before)} fired before any click. "
                            "Ask how EU visitors are handled, since those sessions may never be recorded.")
    else:
        st, note = "pass", "Consent platform present and the accept click was tested; no ad tag depended on it."
    checks.append(check("consent", st, ev, note))

    # 5 consent mode
    ga4 = "Google Analytics 4" in vend
    if not ga4:
        checks.append(check("consent_mode", "unknown", [], "No GA4 hit seen, so consent mode can't be read from traffic."))
    else:
        on = [m for m in cm if m]
        checks.append(check("consent_mode", "pass" if on else "warn", sorted(set(on))[:3],
                            "GA4 hits carry consent-mode parameters." if on else
                            "GA4 hits carry no consent-mode parameters, so modelled conversions and EU gaps are out of Google's view too."))

    # 6 demo form (demo page only)
    demo = rec.get("demo_link")
    forms = rec.get("demo_forms", []) if demo else []
    real_forms = [f for f in forms if any(x["type"] == "email" or "email" in (x["name"] or "").lower() for x in f["fields"])]
    map_ = names("map", every)
    routers = names("router", every)
    if not demo:
        st, note = "warn", "No demo or contact-sales link found on the homepage; ask which page converts."
    elif real_forms:
        st, note = "pass", f"Demo page has a form with an email field ({len(real_forms)} found)."
    elif any(("hsforms" in u or "marketo" in u or "pardot" in u) for u in rec.get("demo_frames", [])):
        st, note = "warn", "The demo form sits in a cross-domain iframe, so its fields can't be read from the page."
    else:
        st, note = "warn", "Demo page found, but no form with an email field rendered (a scheduler, chat or gated flow)."
    checks.append(check("demo_form", st, (["demo link found"] if demo else []) + map_ + routers, note))

    # 7 source capture on the demo form
    fields = [x for f in real_forms for x in f["fields"]]
    hidden = sorted({x["name"] for x in fields if HIDDEN_FIELD_RE.match(x["name"] or "")})
    gclid_in_form = any("gclid" in (x["name"] or "").lower() and "kta-test" in (x.get("value") or "") for x in fields)
    trk = sorted({COOKIE_RULES[k] for k in ("hubspotutk", "_mkto_trk", "visitor_id") if has_cookie(k)})
    if not real_forms:
        st, note = "unknown", "No readable demo form, so source capture could not be checked."
    elif hidden:
        st, note = "pass", (f"Demo form carries hidden source fields ({', '.join(hidden[:4])})"
                            + (", and the test gclid from the landing URL was filled in." if gclid_in_form else "."))
    elif trk:
        st, note = "warn", (f"No hidden source fields on the demo form. A {trk[0]} is set, so the tool can join the fill "
                            "to earlier sessions, but the CRM record itself keeps no source.")
    else:
        st, note = "fail", "No hidden source fields for the CRM and no marketing automation visitor cookie. First touch will rest on the tracking script alone."
    checks.append(check("source_capture", st, hidden + (["test gclid filled"] if gclid_in_form else []) + trk, note))

    # 8 internal UTMs
    bad = [u for u in rec.get("internal_links", []) if any(k.startswith("utm_") for k in parse_qs(urlparse(u).query))]
    # keep only which UTM keys a link carries: paths and values can name the site
    paths = ["internal link tagged " + ", ".join(sorted(k for k in parse_qs(urlparse(u).query) if k.startswith("utm_")))
             for u in bad]
    checks.append(check("internal_utms", "fail" if bad else "pass", paths[:4],
                        f"{len(bad)} internal link(s) carry UTM tags. Clicking one restarts the session as a new campaign "
                        "and overwrites the real source." if bad else "Internal links carry no UTM tags."))

    # info: server side, existing tools, MAP
    checks.append(check("server_side", "info", ["first-party collect endpoint"] if fp else [],
                        "Analytics hits go to the site's own domain, which points at a server-side container." if fp else
                        "No first-party collection endpoint seen."))
    tools = names("attribution", every) + names("intent", every)
    checks.append(check("existing_tools", "info", tools,
                        f"Already running {', '.join(tools)}. Ask what stays, what goes, and which numbers people trust today."
                        if tools else "No attribution or visitor-ID tool seen."))
    checks.append(check("map", "info", map_ + routers,
                        f"Marketing automation: {', '.join(map_)}. Connect it first." if map_ else
                        "No marketing automation script seen on the pages visited; ask which CRM owns leads."))

    pts = [POINTS[c["status"]] for c in checks if c["scored"] and c["status"] in POINTS]
    score = round(100 * sum(pts) / (2 * len(pts))) if pts else None
    tier = next(t for cut, t in TIERS if score is not None and score >= cut) if score is not None else "Unknown"
    gaps = [c["id"] for c in checks if c["scored"] and c["status"] in ("warn", "fail")]
    return {"domain": rec["domain"], "reachable": True, "score": score, "tier": tier, "gaps": gaps, "checks": checks,
            "vendors": sorted(vend), "requests": len(rec.get("requests", []))}

WHY = {
    "tag_manager": "With a tag manager the tracking script goes live the day of kickoff; without one it waits for a site release.",
    "linkedin": "LinkedIn is the main paid channel for most B2B teams. Without the Insight tag, LinkedIn clicks and conversions can't be joined to sessions.",
    "google_ads": "The gclid has to survive from the ad click to the form, or paid search shows up as direct traffic.",
    "consent": "When ad tags wait for the accept click, visitors who never click carry no ad click ID. The team needs to know that gap before judging attribution numbers.",
    "consent_mode": "Consent mode tells Google which hits were consented, so modelled conversions stay honest.",
    "demo_form": "The demo form is where an anonymous session becomes a contact. If it can't be found or read, the join point is unclear.",
    "source_capture": "Hidden source fields or a marketing-automation visitor cookie tie the form fill to the session that came before it.",
    "internal_utms": "A UTM tag on an internal link restarts the session as a new campaign and overwrites the real source.",
    "server_side": "Server-side tagging means fewer sessions lost to ad blockers.",
    "existing_tools": "Another attribution or visitor-ID tool means overlapping numbers; agree which one is the source of truth.",
    "map": "The marketing automation tool decides which connector goes first and how contacts are matched.",
}
