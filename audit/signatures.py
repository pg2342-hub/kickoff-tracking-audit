"""Which vendor a network request, cookie or form belongs to.

Every rule matches on the request URL (host plus path) seen by a real browser, so a finding
always points at a request that fired, not at a script tag that may never run.
"""
import re

# (vendor, group, regex on full URL)
REQUEST_RULES = [
    # tag managers and CDPs
    ("Google Tag Manager", "tag_manager", r"googletagmanager\.com/gtm\.js"),
    ("Segment", "tag_manager", r"cdn\.segment\.(com|io)/|api\.segment\.io/"),
    ("Tealium", "tag_manager", r"tags\.tiqcdn\.com/"),
    ("RudderStack", "tag_manager", r"cdn\.rudderlabs\.com/|rudderstack"),
    # analytics
    ("Google Analytics 4", "analytics", r"google-analytics\.com/(g/collect|g/s/collect)|googletagmanager\.com/gtag/js\?id=G-"),
    # ad pixels
    ("LinkedIn Insight", "ads", r"snap\.licdn\.com/li\.lms-analytics|px\.ads\.linkedin\.com/|dc\.ads\.linkedin\.com/"),
    ("Google Ads", "ads", r"googleadservices\.com/pagead/conversion|googleads\.g\.doubleclick\.net/pagead|google\.com/pagead/1p-user-list|googletagmanager\.com/gtag/js\?id=AW-|google\.com/ccm/collect"),
    ("Meta Pixel", "ads", r"connect\.facebook\.net/.*/fbevents\.js|facebook\.com/tr[/?]"),
    ("Microsoft Ads", "ads", r"bat\.bing\.com/"),
    ("Reddit Ads", "ads", r"redditstatic\.com/ads/pixel|alb\.reddit\.com/"),
    ("X Ads", "ads", r"static\.ads-twitter\.com/|analytics\.twitter\.com/"),
    ("G2 buyer intent", "intent", r"tracking\.g2crowd\.com/|g2\.com/static/tracker"),
    # attribution and account-identification tools already on the site
    ("Dreamdata", "attribution", r"dreamdata\.(cloud|io)/"),
    ("HockeyStack", "attribution", r"hockeystack\.com/"),
    ("Marketo Measure (Bizible)", "attribution", r"cdn\.bizible\.com/|cdn\.bizibly\.com/"),
    ("Factors.ai", "attribution", r"app\.factors\.ai/|factors\.ai/sdk"),
    ("6sense", "attribution", r"j\.6sc\.co/|6sc\.co/|epsilon\.6sense\.com/"),
    ("Demandbase", "attribution", r"tag\.demandbase\.com/|api\.company-target\.com/"),
    ("Clearbit Reveal", "attribution", r"tag\.clearbitscripts\.com/|reveal\.clearbit\.com/"),
    ("RB2B", "attribution", r"rb2b\.com/|b2bjsstore\.s3"),
    ("Warmly", "attribution", r"warmly\.ai/|opps-widget\.getwarmly\.com/"),
    ("Mutiny", "attribution", r"client-registry\.mutinycdn\.com/|mutinycdn\.com/"),
    ("Koala", "attribution", r"cdn\.getkoala\.com/|api2\.getkoala\.com/"),
    ("Common Room", "attribution", r"cdn\.cr-relay\.com/"),
    # marketing automation and forms
    ("HubSpot", "map", r"js(-[a-z]{2}\d)?\.hs-scripts\.com/|js(-[a-z]{2}\d)?\.hs-analytics\.net/|track(-[a-z]{2}\d)?\.hubspot\.com/|"
                       r"js(-[a-z]{2}\d)?\.hsforms\.net/|forms(-[a-z]{2}\d)?\.hsforms\.com/|js(-[a-z]{2}\d)?\.hscollectedforms\.net/|js(-[a-z]{2}\d)?\.hs-banner\.com/"),
    ("Marketo", "map", r"munchkin\.marketo\.net/|\.mktoresp\.com/|//[a-z0-9-]+\.marketo\.com/|mktoForms"),
    ("Pardot (Account Engagement)", "map", r"pi\.pardot\.com/|go\.pardot\.com/|pardot\.com/pd\.js"),
    ("Eloqua", "map", r"img\.en25\.com/|elqcfg|eloqua\.com/"),
    # scheduling routers on demo pages
    ("Chili Piper", "router", r"js\.chilipiper\.com/|\.chilipiper\.com/marketing\.js"),
    ("Default", "router", r"import-cdn\.default\.com/|default\.com/v2"),
    ("Calendly", "router", r"assets\.calendly\.com/|calendly\.com/assets/external"),
    # consent platforms
    ("OneTrust", "consent", r"cdn\.cookielaw\.org/|onetrust\.com/|optanon"),
    ("Cookiebot", "consent", r"consent\.cookiebot\.(com|eu)/|consentcdn\.cookiebot"),
    ("Usercentrics", "consent", r"app\.usercentrics\.eu/|usercentrics\.eu/browser-ui|web\.cmp\.usercentrics"),
    ("Osano", "consent", r"cmp\.osano\.com/"),
    ("CookieYes", "consent", r"cdn-cookieyes\.com/"),
    ("Termly", "consent", r"app\.termly\.io/"),
    ("Iubenda", "consent", r"cdn\.iubenda\.com/"),
    ("Didomi", "consent", r"sdk\.privacy-center\.org/|didomi"),
    ("Ketch", "consent", r"global\.ketchcdn\.com/"),
    ("TrustArc", "consent", r"consent\.trustarc\.com/|truste\.com/"),
    ("Transcend", "consent", r"transcend-cdn\.com/|transcend\.io/cm"),
    ("Termageddon", "consent", r"termageddon\.com/"),
]
_COMPILED = [(v, g, re.compile(p, re.I)) for v, g, p in REQUEST_RULES]

# Cookies that prove a click ID or form-tracking cookie gets stored (name prefix -> meaning)
COOKIE_RULES = {
    "_gcl_au": "Google Ads click ID linker",
    "_gcl_aw": "Google Ads click ID",
    "li_fat_id": "LinkedIn click ID",
    "_fbp": "Meta browser ID",
    "_fbc": "Meta click ID",
    "hubspotutk": "HubSpot visitor cookie",
    "_mkto_trk": "Marketo visitor cookie",
    "visitor_id": "Pardot visitor cookie",
    "_ga": "Google Analytics client ID",
    "ajs_anonymous_id": "Segment anonymous ID",
}

HIDDEN_FIELD_RE = re.compile(r"^(utm_(source|medium|campaign|term|content)|gclid|fbclid|li_fat_id|msclkid|"
                             r"(first|last|original)_?(touch_?)?(source|utm|channel|referrer)|lead_?source(_detail)?|referrer|"
                             r"landing_?page)", re.I)

DEMO_LINK_RE = re.compile(r"\b(book|get|request|schedule|see|watch)\s+(a\s+|your\s+)?(free\s+|personali[sz]ed\s+|live\s+)?demo\b|"
                          r"\btalk\s+to\s+(sales|an?\s+expert)\b|\bcontact\s+sales\b", re.I)
DEMO_HREF_RE = re.compile(r"/(demo|get-a-demo|request-a-demo|request-demo|book-a-demo|contact-sales|talk-to-sales|sales)(/|\?|$)", re.I)

ACCEPT_SELECTORS = [
    "#onetrust-accept-btn-handler",
    "#CybotCookiebotDialogBodyLevelButtonLevelOptinAllowAll",
    "#CybotCookiebotDialogBodyButtonAccept",
    "#hs-eu-confirmation-button",
    "[data-testid='uc-accept-all-button']",
    "button.osano-cm-accept-all",
    "button[data-cky-tag='accept-button']",
    "#truste-consent-button",
    "#didomi-notice-agree-button",
]
ACCEPT_TEXT_RE = re.compile(r"^\s*(accept( all)?( cookies)?|allow( all)?( cookies)?|i agree|agree( and close)?|got it|ok(ay)?)\s*$", re.I)


def classify_url(url):
    """All (vendor, group) pairs a request URL matches."""
    return [(v, g) for v, g, rx in _COMPILED if rx.search(url)]


def ga_consent_mode(url):
    """Google consent-mode parameters on a GA4 or Ads hit: gcs (state) / gcd (defaults)."""
    if "collect" not in url:
        return None
    m = re.search(r"[?&](gcs|gcd)=([^&]+)", url)
    return m.group(0).lstrip("?&") if m else ""


def first_party_collect(url, site_domain):
    """A GA4 collect hit sent to the site's own domain (or a subdomain) points at a server-side container."""
    host = re.sub(r"^https?://([^/]+).*", r"\1", url).lower()
    d = site_domain.lower()
    if not (host == d or host.endswith("." + d)):
        return False
    return bool(re.search(r"/g/collect\?|/collect\?v=2", url))


def self_vendor(vendor, site_domain):
    """True when the detected vendor is the site's own product (a scheduler vendor's site loads its scheduler)."""
    stem = re.sub(r"[^a-z]", "", vendor.lower())[:6]
    return len(stem) >= 5 and stem in re.sub(r"[^a-z]", "", site_domain.lower())
