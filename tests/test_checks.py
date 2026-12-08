from audit.checks import assess
from audit.signatures import classify_url, first_party_collect


def req(url, phase="before_consent"):
    return {"phase": phase, "url": url, "type": "script"}


def base(**kw):
    rec = {"domain": "example.com", "final_url": "https://www.example.com/", "title": "Example", "blocked": False,
           "banner": "", "requests": [], "cookies_before": [], "cookies_after": [], "internal_links": [],
           "demo_link": {"href": "https://www.example.com/demo", "text": "Book a demo"}, "demo_forms": [], "home_forms": []}
    rec.update(kw)
    return rec


def by_id(a):
    return {c["id"]: c for c in a["checks"]}


def test_vendor_rules():
    assert ("LinkedIn Insight", "ads") in classify_url("https://px.ads.linkedin.com/collect?pid=1")
    assert ("Google Tag Manager", "tag_manager") in classify_url("https://www.googletagmanager.com/gtm.js?id=GTM-X")
    assert ("HubSpot", "map") in classify_url("https://js.hs-scripts.com/123.js")
    assert ("OneTrust", "consent") in classify_url("https://cdn.cookielaw.org/scripttemplates/otSDKStub.js")
    assert classify_url("https://www.example.com/app.js") == []
    assert first_party_collect("https://sgtm.example.com/g/collect?v=2", "example.com")
    assert not first_party_collect("https://www.google-analytics.com/g/collect?v=2", "example.com")


def test_opt_in_consent_and_form_without_source():
    rec = base(banner="onetrust-banner-sdk",
               requests=[req("https://www.googletagmanager.com/gtm.js?id=GTM-1"),
                         req("https://cdn.cookielaw.org/x.js"),
                         req("https://px.ads.linkedin.com/collect?pid=1", "after_accept")],
               demo_forms=[{"fields": [{"name": "email", "type": "email"}, {"name": "company", "type": "text"}]}])
    c = by_id(assess(rec))
    assert c["consent"]["status"] == "warn" and "after accept" in " ".join(c["consent"]["evidence"])
    assert c["linkedin"]["status"] == "pass"
    assert c["source_capture"]["status"] == "fail"
    assert c["tag_manager"]["status"] == "pass"


def test_hidden_fields_and_internal_utms():
    rec = base(demo_forms=[{"fields": [{"name": "email", "type": "email"}, {"name": "utm_source", "type": "hidden"},
                                       {"name": "gclid", "type": "hidden"}]}],
               internal_links=["https://www.example.com/pricing?utm_source=nav", "https://www.example.com/about"])
    a = assess(rec)
    c = by_id(a)
    assert c["source_capture"]["status"] == "pass"
    assert c["internal_utms"]["status"] == "fail" and c["internal_utms"]["evidence"] == ["internal link tagged utm_source"]
    assert c["tag_manager"]["status"] == "warn"
    assert 0 <= a["score"] <= 100


def test_marketing_cookie_counts_as_source_capture():
    rec = base(cookies_after=["hubspotutk"], demo_forms=[{"fields": [{"name": "email", "type": "email"}]}],
               requests=[req("https://js.hs-scripts.com/1.js")])
    assert by_id(assess(rec))["source_capture"]["status"] == "warn"


def test_partial_opt_in_and_opt_out_info():
    rec = base(accept_clicked="#x", requests=[req("https://cdn.cookielaw.org/x.js"),
                                              req("https://googleads.g.doubleclick.net/pagead/x"),
                                              req("https://px.ads.linkedin.com/collect", "after_accept")])
    assert by_id(assess(rec))["consent"]["status"] == "warn"
    rec = base(requests=[req("https://cdn.cookielaw.org/x.js"), req("https://px.ads.linkedin.com/collect")])
    c = by_id(assess(rec))["consent"]
    assert c["status"] == "info" and c["scored"]


def test_self_vendor_and_regional_hubspot():
    rec = base(domain="calendly.com", final_url="https://calendly.com/",
               requests=[req("https://assets.calendly.com/assets/external/widget.js"), req("https://js-eu1.hs-scripts.com/1.js")])
    a = assess(rec)
    assert "Calendly" not in a["vendors"] and "HubSpot" in a["vendors"]


def test_gclid_capture():
    rec = base(gclid_cookie=True, requests=[req("https://googleads.g.doubleclick.net/pagead/x")])
    assert by_id(assess(rec))["google_ads"]["status"] == "pass"
    rec = base(requests=[req("https://googleads.g.doubleclick.net/pagead/x")])
    assert by_id(assess(rec))["google_ads"]["status"] == "warn"
    assert by_id(assess(base()))["google_ads"]["status"] == "info"


def test_blocked_site_is_unreachable():
    a = assess(base(blocked=True, title="Just a moment..."))
    assert a["reachable"] is False and a["checks"] == []


def test_ga_consent_mode_read():
    rec = base(requests=[req("https://region1.google-analytics.com/g/collect?v=2&gcs=G111&tid=G-1")])
    assert by_id(assess(rec))["consent_mode"]["status"] == "pass"
    rec = base(requests=[req("https://region1.google-analytics.com/g/collect?v=2&tid=G-1")])
    assert by_id(assess(rec))["consent_mode"]["status"] == "warn"
