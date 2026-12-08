# kickoff-tracking-audit

Demo page: https://pranavgudise.dev/kickoff-tracking-audit/

An attribution platform's onboarding stalls on the customer's website more often than on the platform itself. Ad clicks lose their click IDs, an opt-in cookie banner hides part of the traffic, the demo form drops the visitor's source, or an internal link tagged with UTMs overwrites it. This build finds those problems from the public website alone, before the kickoff call, and writes the punch list the onboarding lead sends ahead of the call.

1. **Visit.** Headless Chromium opens each homepage as a first-time visitor, landing with a test Google Ads click ID, and waits for tags to fire. It records every network request and cookie, then clicks the cookie banner's accept button if there is one and records what fires after that. It follows the homepage's demo or contact-sales link and reads the forms on that page, including their hidden fields.
2. **Check.** Code rules (no model) turn the raw visit into eight checks and three context items: install path (tag manager), LinkedIn Insight, Google Ads click capture, consent behaviour, Google consent mode, demo form, source capture on the form, UTM tags on internal links, plus server-side tagging, attribution tools already live, and the marketing automation tool. Every finding points at a request, cookie, field or link that was actually seen.
3. **Punch list.** Claude Opus 5.5 reads one site's checks (never its name or address) and writes 2 to 5 items with an owner and a when (before kickoff, week 1, ask in discovery), plus discovery questions. A code check drops any item that cites a check that passed or does not exist.

## Run

```
pip install -r requirements.txt
playwright install chromium
python scripts/crawl.py          # runs/crawl/<domain>.json
python scripts/assess.py         # runs/findings.json
python scripts/punchlists.py     # Message Batches API (ANTHROPIC_API_KEY)
python scripts/build_demo.py     # docs/index.html
pytest -q
```

The `record` workflow runs it in GitHub Actions and publishes the page.

## Notes

- The 60 sites in `data/sites.json` are public B2B SaaS websites picked by software category, not by how good their tracking looked. Raw visits are not committed, and site numbers come from a secret-keyed shuffle, so published results can't be matched back to the list.
- A vendor's own product found on its own site (a scheduler on the scheduler company's site) is left out.
- Visits come from a US runner, so consent behaviour is what a US visitor sees. EU visitors may get a stricter banner; the punch lists say to ask.
- A site that stops the automated browser at a bot check, times out, or returns a server error is reported and not scored.
