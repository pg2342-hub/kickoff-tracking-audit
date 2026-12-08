"""Visit each site the way a first-time visitor would and record what fires.

    python scripts/crawl.py                 # all sites in data/sites.json -> runs/crawl/<domain>.json
    python scripts/crawl.py --only gong.io  # one site

For each site: load the homepage and wait, without touching anything (phase "before consent").
Then click the cookie banner's accept button if there is one (phase "after accept").
Then follow the homepage's demo or contact-sales link and read the forms on that page.
Network requests, cookies, internal links and form fields are saved raw; scripts/assess.py
turns them into checks.
"""
import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urljoin, urlparse

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from audit.signatures import ACCEPT_SELECTORS, ACCEPT_TEXT_RE, DEMO_HREF_RE, DEMO_LINK_RE  # noqa: E402

OUT = ROOT / "runs/crawl"
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/131.0.0.0 Safari/537.36")
SETTLE = 7  # seconds to let tags fire after load
TEST_GCLID = "kta-test-gclid"  # a fake Google Ads click ID: does it reach the cookie and the form?
BLOCK_TITLES = re.compile(r"just a moment|access denied|attention required|are you a robot|verify you are human|security checkpoint|^\d{3}:|web server is returning", re.I)

LINKS_JS = """() => Array.from(document.querySelectorAll('a[href]')).map(a => ({
  href: a.href, text: (a.innerText || a.getAttribute('aria-label') || '').trim().slice(0, 80)}))"""
FORMS_JS = """() => Array.from(document.querySelectorAll('form')).map(f => ({
  action: f.getAttribute('action') || '', id: f.id || '', cls: f.className || '',
  fields: Array.from(f.querySelectorAll('input,select,textarea')).map(i => ({
    name: i.name || i.id || '', type: (i.type || i.tagName).toLowerCase(),
    value: i.type === 'hidden' ? String(i.value || '').slice(0, 80) : ''}))}))"""
BANNER_JS = """() => {
  const ids = ['onetrust-banner-sdk','CybotCookiebotDialog','hs-eu-cookie-confirmation','usercentrics-root',
    'didomi-host','truste-consent-track','cky-consent','termly-code-snippet-support','osano-cm-dialog'];
  for (const id of ids) { const e = document.getElementById(id); if (e && e.offsetHeight > 0) return id; }
  const els = Array.from(document.querySelectorAll('div,section,aside,dialog')).filter(e => {
    const t = (e.innerText || '').toLowerCase(); const s = getComputedStyle(e);
    return t.length < 1500 && t.includes('cookie') && (s.position === 'fixed' || s.position === 'sticky') && e.offsetHeight > 30;
  });
  return els.length ? 'generic' : '';
}"""


def same_site(url, domain):
    host = urlparse(url).netloc.lower()
    return host == domain or host.endswith("." + domain)


async def frame_forms(page):
    out = []
    for fr in page.frames:
        try:
            forms = await fr.evaluate(FORMS_JS)
        except Exception:
            continue
        for f in forms:
            f["frame"] = fr.url if fr != page.main_frame else ""
            out.append(f)
    return out


async def click_accept(page):
    for sel in ACCEPT_SELECTORS:
        try:
            loc = page.locator(sel).first
            if await loc.count() and await loc.is_visible():
                await loc.click(timeout=3000)
                return sel
        except Exception:
            pass
    try:
        buttons = page.locator("button, a[role=button]")
        n = min(await buttons.count(), 80)
        for i in range(n):
            b = buttons.nth(i)
            try:
                txt = (await b.inner_text(timeout=500)).strip()
            except Exception:
                continue
            if ACCEPT_TEXT_RE.match(txt) and await b.is_visible():
                await b.click(timeout=3000)
                return f"text:{txt}"
    except Exception:
        pass
    return ""


async def visit(browser, domain):
    rec = {"domain": domain, "started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "requests": [], "error": ""}
    ctx = await browser.new_context(user_agent=UA, viewport={"width": 1440, "height": 900}, locale="en-US")
    page = await ctx.new_page()
    phase = {"name": "before_consent"}
    def on_req(r):
        m = re.search(r"[?&](gcs|gcd)=([^&]+)", r.url) if "collect" in r.url else None
        rec["requests"].append({"phase": phase["name"], "url": r.url[:600], "type": r.resource_type,
                                "consent_mode": m.group(0).lstrip("?&") if m else ""})
    page.on("request", on_req)
    try:
        try:
            resp = await page.goto(f"https://www.{domain}/?gclid={TEST_GCLID}", wait_until="domcontentloaded", timeout=45000)
        except Exception:
            resp = await page.goto(f"https://{domain}/?gclid={TEST_GCLID}", wait_until="domcontentloaded", timeout=45000)
        rec["status"] = resp.status if resp else None
        await page.wait_for_timeout(SETTLE * 1000)
        rec["final_url"] = page.url
        rec["title"] = (await page.title())[:120]
        rec["blocked"] = bool(BLOCK_TITLES.search(rec["title"] or "")) or (rec["status"] or 0) >= 400
        rec["banner"] = await page.evaluate(BANNER_JS)
        rec["cookies_before"] = sorted({c["name"] for c in await ctx.cookies()})
        home_links = await page.evaluate(LINKS_JS)
        rec["home_forms"] = await frame_forms(page)
        phase["name"] = "after_accept"
        rec["accept_clicked"] = await click_accept(page)
        if rec["accept_clicked"]:
            await page.wait_for_timeout(5000)
        rec["cookies_after"] = sorted({c["name"] for c in await ctx.cookies()})
        # demo page
        final_domain = urlparse(page.url).netloc.lower().removeprefix("www.") or domain
        cands = [l for l in home_links if l["href"].startswith("http") and same_site(l["href"], final_domain)
                 and (DEMO_LINK_RE.search(l["text"] or "") or DEMO_HREF_RE.search(urlparse(l["href"]).path))]
        demo = cands[0] if cands else None
        rec["demo_link"] = demo
        rec["internal_links"] = [l["href"] for l in home_links if same_site(l["href"], final_domain)]
        if demo:
            phase["name"] = "demo_page"
            await page.goto(demo["href"], wait_until="domcontentloaded", timeout=45000)
            await page.wait_for_timeout(SETTLE * 1000)
            try:
                await page.wait_for_selector("form", timeout=6000)
            except Exception:
                pass
            rec["demo_url"] = page.url
            rec["demo_forms"] = await frame_forms(page)
            rec["demo_frames"] = [f.url[:300] for f in page.frames if f != page.main_frame]
            rec["internal_links"] += [l["href"] for l in await page.evaluate(LINKS_JS) if same_site(l["href"], final_domain)]
            rec["cookies_demo"] = sorted({c["name"] for c in await ctx.cookies()})
        rec["gclid_cookie"] = any(c["name"].startswith("_gcl_aw") and TEST_GCLID in c["value"] for c in await ctx.cookies())
    except Exception as e:  # keep what we have
        rec["error"] = f"{type(e).__name__}: {str(e)[:200]}"
    finally:
        await ctx.close()
    rec["internal_links"] = sorted(set(rec.get("internal_links", [])))
    return rec


async def main(only, workers, resume=False):
    sites = json.loads((ROOT / "data/sites.json").read_text())["sites"]
    if only:
        sites = [s for s in sites if s[0] in only]
    OUT.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(workers)
    async with async_playwright() as p:
        browser = await p.chromium.launch()

        async def one(domain):
            async with sem:
                try:
                    rec = await asyncio.wait_for(visit(browser, domain), timeout=150)
                except asyncio.TimeoutError:
                    rec = {"domain": domain, "requests": [], "error": "TimeoutError: site visit took over 150 s"}
                (OUT / f"{domain}.json").write_text(json.dumps(rec, indent=1))
                done.append(domain)
                print(f"{len(done)} of {len(todo)} sites visited", flush=True)  # no names in public logs

        done = []
        todo = [s[0] for s in sites if not (resume and (OUT / f"{s[0]}.json").exists())]
        await asyncio.gather(*(one(d) for d in todo))
        await browser.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--resume", action="store_true", help="skip sites already on disk")
    a = ap.parse_args()
    asyncio.run(main(a.only, a.workers, a.resume))
