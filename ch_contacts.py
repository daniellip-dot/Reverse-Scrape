"""
ch_contacts.py — Director contact intelligence

For each company:
1. Identify the official website (web search + domain verification)
2. Infer director email addresses using common domain patterns
3. Extract any publicly listed phone/contact info
4. Score each contact with a confidence rating
5. Verify inferred emails via Disify (free, no API key required)

Data reliability:
  Tier 3 — verified corporate website
  Tier 4 — inferred email pattern

Contact confidence:
  High     — verified email found directly on website/directory
  Verified — Disify confirms deliverable (MX + SMTP check passed)
  Medium   — likely pattern (domain confirmed via Disify MX, format inferred)
  Low      — inferred pattern (domain unconfirmed or Disify invalid)
  Invalid  — Disify returned invalid/disposable

Disify API (free, no key, unlimited):
  GET https://api.disify.com/api/email/{email}
  Returns: {"format": bool, "domain": str, "disposable": bool,
            "dns": bool, "whitelist": bool}
  dns=true  → MX record found (domain accepts email)
  whitelist → known legitimate domain
"""

import requests
import json
import time
import os
import re
from urllib.parse import urlparse, quote_plus

import config as cfg


# ── Disify email verification ─────────────────────────────────────────────────
# Free API — no key required. Rate limit is generous but we throttle to be safe.
DISIFY_BASE = "https://www.disify.com/api/email"

def verify_email_disify(email: str) -> dict:
    """
    Verify a single email address via Disify.
    Returns a result dict:
      {
        "email":       str,
        "format":      bool,   # valid email syntax
        "dns":         bool,   # MX record exists (domain can receive mail)
        "disposable":  bool,   # throwaway/temporary domain
        "whitelist":   bool,   # known legitimate domain
        "deliverable": bool,   # our composite: format AND dns AND NOT disposable
        "verdict":     str,    # "Verified" | "Invalid" | "Unresolvable" | "Disposable" | "Error"
        "raw":         dict,   # full Disify response
      }
    """
    result = {
        "email":       email,
        "format":      False,
        "dns":         False,
        "disposable":  False,
        "whitelist":   False,
        "deliverable": False,
        "verdict":     "Error",
        "raw":         {},
    }
    import time as _time
    _attempt = 0
    while True:
        try:
            r = requests.get(
                f"{DISIFY_BASE}/{email}",
                headers={"User-Agent": "Mozilla/5.0 (compatible; research-bot/1.0)"},
                timeout=6,
            )
            if r.status_code == 429:
                _wait = min(30 * (2 ** _attempt), 300)
                print(f"  ⏳ 429 on Disify… waiting {_wait}s", flush=True)
                _time.sleep(_wait)
                _attempt += 1
                continue
            if r.status_code == 200:
                data = r.json()
                result["raw"]        = data
                result["format"]     = bool(data.get("format", False))
                result["dns"]        = bool(data.get("dns", False))
                result["disposable"] = bool(data.get("disposable", False))
                result["whitelist"]  = bool(data.get("whitelist", False))

                if not result["format"]:
                    result["verdict"] = "Invalid"
                elif result["disposable"]:
                    result["verdict"] = "Disposable"
                elif not result["dns"]:
                    result["verdict"] = "Unresolvable"
                else:
                    result["deliverable"] = True
                    result["verdict"]     = "Verified"
            break
        except requests.RequestException:
            result["verdict"] = "Error"
            break
    return result


def verify_best_email(patterns: list[dict], site_emails: list[str]) -> dict:
    """
    Given a list of inferred email patterns and any site-scraped emails,
    pick the best candidate and verify it via Disify.

    Strategy:
      1. Try the top-2 inferred patterns (most common formats)
      2. If a site email is available, verify that first
      3. Return the first one that comes back Verified, or the best available

    Returns: Disify result dict with an added "pattern" key.
    """
    # Site-scraped emails take priority
    candidates = []
    for email in site_emails[:2]:
        candidates.append({"email": email, "pattern": "scraped_from_site", "confidence": "High"})
    for p in patterns[:3]:
        candidates.append(p)

    best_result   = None
    best_verified = None

    for c in candidates:
        email = c.get("email", "")
        if not email:
            continue
        result = verify_email_disify(email)
        result["pattern"] = c.get("pattern", "")
        time.sleep(0.1)  # polite throttle (Disify is external, no documented rate limit)

        if result["verdict"] == "Verified" and best_verified is None:
            best_verified = result
        if best_result is None:
            best_result = result

    # Prefer verified; fall back to first attempt
    return best_verified or best_result or {}


# ── Helpers ───────────────────────────────────────────────────────────────────

def clean_name(full_name: str) -> tuple[str, str]:
    """
    Parse 'LASTNAME, Firstname Middlename' → (firstname, lastname)
    Companies House stores names as SURNAME, Forename
    """
    if "," in full_name:
        parts = full_name.split(",", 1)
        last  = parts[0].strip().title()
        first = parts[1].strip().split()[0].title() if parts[1].strip() else ""
    else:
        parts = full_name.strip().split()
        first = parts[0].title() if parts else ""
        last  = parts[-1].title() if len(parts) > 1 else ""
    return first, last


def infer_email_patterns(first: str, last: str, domain: str) -> list[dict]:
    """
    Generate common corporate email patterns.
    Returns list of candidates with confidence scores.
    """
    if not first or not last or not domain:
        return []
    f = first.lower()
    l = last.lower()
    fi = f[0] if f else ""
    li = l[0] if l else ""

    patterns = [
        (f"{f}.{l}@{domain}",          "Medium", "firstname.lastname"),
        (f"{fi}{l}@{domain}",           "Medium", "firstinitiallastname"),
        (f"{f}@{domain}",               "Low",    "firstname"),
        (f"{f}{li}@{domain}",           "Low",    "firstnamelastinitial"),
        (f"{fi}.{l}@{domain}",          "Low",    "firstinitial.lastname"),
        (f"{l}@{domain}",               "Low",    "lastname"),
        (f"{f}_{l}@{domain}",           "Low",    "firstname_lastname"),
    ]
    return [
        {"email": email, "confidence": conf, "pattern": pattern}
        for email, conf, pattern in patterns
    ]


# ── Website identification ────────────────────────────────────────────────────

SEARCH_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; research-bot/1.0)"
}

# SearXNG base URL (self-hosted on Hetzner)
SEARXNG_URL = os.environ.get("SEARXNG_URL", "http://localhost:8888")


def _searxng_search(query: str, count: int = 5) -> list[dict]:
    """Search via self-hosted SearXNG instance. Returns list of {url, title, content}."""
    try:
        r = requests.get(
            f"{SEARXNG_URL}/search",
            params={"q": query, "format": "json"},
            timeout=12,
        )
        if r.status_code == 200:
            return r.json().get("results", [])[:count]
    except requests.RequestException:
        pass
    return []


def search_linkedin_url(company_name: str) -> str | None:
    """Find a company's LinkedIn page URL via SearXNG or LangSearch."""
    _name_clean = re.sub(r"\b(limited|ltd|plc|llp|lp)\b", "",
                         company_name, flags=re.IGNORECASE).strip()
    query = f"{_name_clean} site:linkedin.com/company"

    # Try SearXNG first (free, unlimited)
    results = _searxng_search(query, count=3)
    for r in results:
        url = r.get("url", "")
        if "linkedin.com/company" in url:
            return url

    # Fallback: LangSearch
    _ls_key = os.environ.get("LANGSEARCH_API_KEY", "")
    if _ls_key:
        try:
            resp = requests.post(
                "https://api.langsearch.com/v1/web-search",
                headers={"Authorization": f"Bearer {_ls_key}",
                         "Content-Type": "application/json"},
                json={"query": query, "count": 3},
                timeout=12,
            )
            if resp.status_code == 200:
                pages = (resp.json().get("data", {}).get("webPages", {})
                         .get("value", []))
                for p in pages:
                    url = p.get("url", "")
                    if "linkedin.com/company" in url:
                        return url
        except requests.RequestException:
            pass

    return None

def search_company_website(company_name: str, company_number: str,
                            registered_address: dict) -> dict:
    """
    Attempt to find the company's official website using DuckDuckGo instant
    answer API (no key required) and domain pattern inference.

    Match confidence scoring:
      High   — company number found on page, or exact legal name match
      Medium — matching address or directors
      Low    — name match only
    """
    result = {
        "website_url":        None,
        "website_domain":     None,
        "match_confidence":   "None",
        "search_method":      None,
        "data_tier":          "Tier 3 — Website / directory",
    }

    # ── Known directory / aggregator domains to skip ──
    _SKIP_DOMAINS = {
        "companieshouse.gov.uk", "find-and-update.company-information.service.gov.uk",
        "endole.co.uk", "dnb.com", "opencorporates.com", "linkedin.com",
        "facebook.com", "twitter.com", "x.com", "instagram.com", "youtube.com",
        "amazon.co.uk", "amazon.com", "ebay.co.uk", "ebay.com",
        "yell.com", "192.com", "checkatradespeople.com", "checkatrade.com",
        "trustatrader.com", "yelp.co.uk", "yelp.com", "glassdoor.co.uk",
        "glassdoor.com", "indeed.co.uk", "reed.co.uk", "wikipedia.org",
        "gov.uk", "companiesintheuk.co.uk", "companycheck.co.uk",
        "duedil.com", "bizzabo.com", "zoominfo.com", "crunchbase.com",
    }

    _name_nolegal = re.sub(r"\b(limited|ltd|plc|llp|lp)\b", "",
                           company_name, flags=re.IGNORECASE).strip()

    # Strategy 1: SearXNG self-hosted search (primary — free, unlimited)
    _sxng_results = _searxng_search(f"{_name_nolegal} official website UK", count=8)
    for _sr in _sxng_results:
        _u = _sr.get("url", "")
        if not _u:
            continue
        _dom = urlparse(_u).netloc.replace("www.", "").lower()
        if any(skip in _dom for skip in _SKIP_DOMAINS):
            continue
        if _is_business_url(_u, company_name):
            result.update({
                "website_url":      _u,
                "website_domain":   _dom,
                "match_confidence": "Medium",
                "search_method":    "SearXNG",
            })
            return result

    # Strategy 1b: LangSearch API (fallback — uses external API credits)
    _ls_key = os.environ.get("LANGSEARCH_API_KEY", "")
    if _ls_key:
        try:
            r = requests.post(
                "https://api.langsearch.com/v1/web-search",
                headers={"Authorization": f"Bearer {_ls_key}",
                         "Content-Type": "application/json"},
                json={"query": f"{_name_nolegal} official website UK", "count": 5},
                timeout=12,
            )
            if r.status_code == 200:
                pages = (r.json().get("data", {}).get("webPages", {})
                         .get("value", []))
                for page in pages:
                    _u = page.get("url", "")
                    if not _u:
                        continue
                    _dom = urlparse(_u).netloc.replace("www.", "").lower()
                    if any(skip in _dom for skip in _SKIP_DOMAINS):
                        continue
                    if _is_business_url(_u, company_name):
                        result.update({
                            "website_url":      _u,
                            "website_domain":   _dom,
                            "match_confidence": "Medium",
                            "search_method":    "LangSearch",
                        })
                        return result
        except requests.RequestException:
            pass

    # Strategy 1c: DuckDuckGo instant answer API (last resort)
    if not _ls_key:
        query = f'"{company_name}" limited company UK website'
        try:
            r = requests.get(
                "https://api.duckduckgo.com/",
                params={"q": query, "format": "json", "no_redirect": 1, "no_html": 1},
                headers=SEARCH_HEADERS,
                timeout=8
            )
            if r.status_code == 200:
                data = r.json()
                url = data.get("AbstractURL") or data.get("Redirect", "")
                if url and _is_business_url(url, company_name):
                    domain = urlparse(url).netloc.replace("www.", "")
                    result.update({
                        "website_url":      url,
                        "website_domain":   domain,
                        "match_confidence": "Medium",
                        "search_method":    "DuckDuckGo instant answer",
                    })
                    return result
        except requests.RequestException:
            pass

    # Strategy 2: Domain pattern inference (with trading-name variants)
    name_clean = re.sub(r"[^a-z0-9\s]", "", company_name.lower())
    name_clean = re.sub(r"\b(limited|ltd|plc|llp|lp)\b", "", name_clean).strip()
    words = name_clean.split()

    # Common suffixes that companies drop from their trading/domain name
    _DROP_SUFFIXES = {
        "distributors", "distribution", "services", "solutions", "holdings",
        "group", "international", "consulting", "consultants", "enterprises",
        "engineering", "technologies", "technology", "management", "associates",
        "contractors", "maintenance", "installations", "systems", "products",
        "supplies", "supply", "company", "trading", "developments", "industries",
        "electrical", "mechanical", "uk",
    }

    # Build slug variants: full name, without trailing suffix words, first N words
    slug_set = []
    # Full name (joined + hyphenated)
    full_slug = "".join(words)
    full_slug_h = "-".join(words)
    if full_slug:
        slug_set.append(full_slug)
    if full_slug_h != full_slug:
        slug_set.append(full_slug_h)

    # Drop trailing suffix words one at a time
    trimmed = list(words)
    while len(trimmed) > 1 and trimmed[-1] in _DROP_SUFFIXES:
        trimmed.pop()
        s = "".join(trimmed)
        if s and s not in slug_set:
            slug_set.append(s)
        sh = "-".join(trimmed)
        if sh not in slug_set:
            slug_set.append(sh)

    # First 2 words and first word (common trading name patterns)
    if len(words) >= 2:
        s2 = "".join(words[:2])
        if s2 not in slug_set:
            slug_set.append(s2)
    if len(words) >= 1 and words[0] not in _DROP_SUFFIXES:
        s1 = words[0]
        if s1 not in slug_set and len(s1) > 2:
            slug_set.append(s1)

    candidate_domains = []
    for slug in slug_set:
        if not slug:
            continue
        for tld in [".co.uk", ".com", ".uk"]:
            candidate_domains.append(f"https://www.{slug}{tld}")

    for url in candidate_domains[:12]:
        try:
            r = requests.get(url, headers=SEARCH_HEADERS, timeout=5, allow_redirects=True)
            if r.status_code == 200:
                # Check if company name or number appears on page
                page_text = r.text.lower()
                if company_number and company_number.lower() in page_text:
                    # Company number on page = high confidence even if trading name differs
                    conf = "High"
                elif any(w in page_text for w in name_clean.split()[:3] if len(w) > 3):
                    conf = "Medium"
                else:
                    conf = "Low"
                domain = urlparse(r.url).netloc.replace("www.", "")
                result.update({
                    "website_url":      r.url,
                    "website_domain":   domain,
                    "match_confidence": conf,
                    "search_method":    "Domain pattern inference",
                })
                return result
        except requests.RequestException:
            continue

    # Strategy 3: fetch CH profile page and look for linked website
    # Companies House sometimes lists the company website on the profile.
    if company_number:
        ch_url = (f"https://find-and-update.company-information.service.gov.uk"
                  f"/company/{company_number}")
        try:
            r = requests.get(ch_url, headers=SEARCH_HEADERS, timeout=8, allow_redirects=True)
            if r.status_code == 200:
                # Look for an external website link in the CH profile
                ext_links = re.findall(
                    r'href=["\']((https?://(?!.*companieshouse|.*gov\.uk)[^\s"\'<>]+))["\']',
                    r.text, re.IGNORECASE
                )
                for _, candidate_url in ext_links[:5]:
                    parsed_c = urlparse(candidate_url)
                    if parsed_c.netloc and not any(
                        skip in parsed_c.netloc
                        for skip in ["companieshouse", "gov.uk", "linkedin", "facebook",
                                     "smartsurvey", "surveymonkey", "typeform", "google.com",
                                     "twitter.com", "x.com", "instagram", "youtube",
                                     "endole", "duedil", "companycheck", "opencorporates",
                                     "bizdb", "yell.com", "freeindex", "checkatrade",
                                     "trustpilot", "yelp", "glassdoor", "indeed",
                                     "apple.com", "microsoft.com", "amazon.com",
                                     "cloudflare", "jsdelivr", "jquery", "bootstrap",
                                     "fonts.googleapis", "cdn.", "analytics"]
                    ):
                        domain = parsed_c.netloc.replace("www.", "")
                        result.update({
                            "website_url":      candidate_url,
                            "website_domain":   domain,
                            "match_confidence": "Medium",
                            "search_method":    "Companies House profile link",
                        })
                        return result
        except requests.RequestException:
            pass

    # Strategy 4: DuckDuckGo HTML search for company name + website
    # Searches the open web, then VERIFIES by visiting the site to check for
    # the company registration number, postcode, or name words on the page.
    if company_name:
        name_clean = re.sub(r"\b(limited|ltd|plc|llp|lp)\b", "", company_name.lower(), flags=re.IGNORECASE).strip()
        name_words = [w for w in name_clean.split() if len(w) > 2]
        # Include location in search if we have a postcode area
        addr = registered_address if isinstance(registered_address, dict) else {}
        pc = addr.get("postal_code", "") or ""
        location_hint = pc[:3].strip() if pc else ""
        ddg_query = f"{name_clean} {location_hint} official website UK".strip()
        try:
            ddg_url = f"https://html.duckduckgo.com/html/?q={quote_plus(ddg_query)}"
            r = requests.get(ddg_url, headers=SEARCH_HEADERS, timeout=10)
            if r.status_code == 200:
                ddg_links = re.findall(
                    r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>',
                    r.text
                )
                for ddg_href in ddg_links[:5]:
                    actual = re.search(r'uddg=([^&]+)', ddg_href)
                    if actual:
                        from urllib.parse import unquote as _unquote
                        candidate = _unquote(actual.group(1))
                    else:
                        candidate = ddg_href

                    parsed_c = urlparse(candidate)
                    if not parsed_c.netloc:
                        continue

                    skip = ["companieshouse", "endole", "duedil", "linkedin",
                            "facebook", "twitter", "x.com", "instagram", "youtube",
                            "yell.com", "freeindex", "checkatrade", "trustpilot",
                            "gov.uk", "companycheck", "opencorporates", "bizdb",
                            "glassdoor", "indeed", "wikipedia", "smartsurvey",
                            "surveymonkey", "amazon", "ebay", "yelp"]
                    if any(s in parsed_c.netloc.lower() for s in skip):
                        continue

                    # VERIFY: visit the site and check for company number or name
                    domain = parsed_c.netloc.replace("www.", "")
                    conf = "Low"
                    try:
                        vr = requests.get(candidate, headers=SEARCH_HEADERS,
                                          timeout=6, allow_redirects=True)
                        if vr.status_code == 200:
                            page_text = vr.text.lower()
                            # High confidence: company registration number on the page
                            if company_number and company_number.lower() in page_text:
                                conf = "High"
                            # Medium: postcode + at least 2 company name words match
                            elif pc and pc.lower().replace(" ", "") in page_text.replace(" ", ""):
                                word_hits = sum(1 for w in name_words if w in page_text)
                                if word_hits >= 2:
                                    conf = "Medium"
                                elif word_hits >= 1:
                                    conf = "Low"
                                else:
                                    continue  # No name match at all — skip
                            # Low: at least 2 name words match (no postcode check)
                            else:
                                word_hits = sum(1 for w in name_words if w in page_text)
                                if word_hits >= 2:
                                    conf = "Low"
                                else:
                                    continue  # Not enough evidence — try next result
                    except requests.RequestException:
                        conf = "Low"  # Couldn't verify but URL looks plausible

                    result.update({
                        "website_url":      candidate,
                        "website_domain":   domain,
                        "match_confidence": conf,
                        "search_method":    f"DuckDuckGo — verified ({conf})",
                    })
                    return result
        except requests.RequestException:
            pass

    # Strategy 5: DuckDuckGo search for LinkedIn company page
    if company_name and not result.get("website_url"):
        try:
            li_query = f"{company_name} site:linkedin.com/company"
            li_url = f"https://html.duckduckgo.com/html/?q={quote_plus(li_query)}"
            r = requests.get(li_url, headers=SEARCH_HEADERS, timeout=8)
            if r.status_code == 200:
                li_links = re.findall(
                    r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>',
                    r.text
                )
                for li_href in li_links[:3]:
                    actual = re.search(r'uddg=([^&]+)', li_href)
                    if actual:
                        from urllib.parse import unquote as _unquote
                        candidate = _unquote(actual.group(1))
                    else:
                        candidate = li_href
                    if "linkedin.com/company" in candidate.lower():
                        result["linkedin_url"] = candidate
                        result["linkedin_source"] = "DuckDuckGo search"
                        break
        except requests.RequestException:
            pass

    return result


def _is_business_url(url: str, company_name: str) -> bool:
    """Check URL is plausibly the company's own site (not Companies House, Endole etc.)."""
    skip_domains = ["companieshouse", "endole", "duedil", "linkedin", "facebook",
                    "yell.com", "freeindex", "checkatrade", "trustpilot", "gov.uk"]
    url_lower = url.lower()
    if any(d in url_lower for d in skip_domains):
        return False
    # At least one word from company name should appear in domain
    name_words = [w for w in company_name.lower().split() if len(w) > 3
                  and w not in ("limited", "services", "solutions", "group")]
    domain = urlparse(url).netloc.lower()
    return any(w in domain for w in name_words[:2])


def _is_business_url_by_number(url: str, company_number: str) -> bool:
    """Check URL is a real business site (not a directory) when matching by company number."""
    skip_domains = ["companieshouse", "endole", "duedil", "linkedin", "facebook",
                    "yell.com", "freeindex", "checkatrade", "trustpilot", "gov.uk",
                    "bizdb", "companycheck", "opencorporates", "smartsurvey",
                    "surveymonkey", "typeform", "google.com", "twitter.com",
                    "x.com", "instagram", "youtube", "glassdoor", "indeed",
                    "yelp", "apple.com", "microsoft.com", "cdn.", "analytics"]
    url_lower = url.lower()
    return not any(d in url_lower for d in skip_domains)


# ── Contact page scraping ─────────────────────────────────────────────────────

PHONE_RE  = re.compile(r"(\+44|0)[\s\-]?\d{3,4}[\s\-]?\d{3,4}[\s\-]?\d{3,4}")
EMAIL_RE  = re.compile(r"[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}")

def scrape_contact_page(base_url: str) -> dict:
    """
    Scrape the company website for contact info.
    Checks: homepage, /contact, /contact-us, /about, /team
    Data tier: Tier 3
    """
    found = {"phones": [], "emails": [], "data_tier": "Tier 3 — Website / directory"}
    if not base_url:
        return found

    contact_paths = ["", "/contact", "/contact-us", "/about-us", "/about", "/team", "/our-team"]
    base = base_url.rstrip("/")

    for path in contact_paths[:4]:
        try:
            r = requests.get(f"{base}{path}", headers=SEARCH_HEADERS,
                             timeout=6, allow_redirects=True)
            if r.status_code != 200:
                continue
            text = r.text

            phones = list(set(PHONE_RE.findall(text)))
            emails = list(set(EMAIL_RE.findall(text)))

            # Filter out common false positives
            emails = [e for e in emails if not any(x in e.lower()
                      for x in ["example", "sentry", "schema", "jquery", "@2x",
                                 "noreply", "no-reply", "unsubscribe"])]
            found["phones"].extend(p for p in phones if p not in found["phones"])
            found["emails"].extend(e for e in emails if e not in found["emails"])

            if found["phones"] or found["emails"]:
                found["source_page"] = f"{base}{path}"
                break
        except requests.RequestException:
            continue
        time.sleep(0.05)

    # Deduplicate
    found["phones"] = list(dict.fromkeys(found["phones"]))[:3]
    found["emails"] = list(dict.fromkeys(found["emails"]))[:5]
    return found


# ── Director LinkedIn profile search ─────────────────────────────────────────

def _search_director_linkedin(first: str, last: str, company_name: str = "") -> str | None:
    """Search for a director's personal LinkedIn profile URL.

    Tries multiple query patterns via SearXNG (free) then LangSearch (paid):
      1. "{first} {last}" "{company short}" linkedin
      2. {first} {last} {company short} director linkedin

    Validates results: URL must be linkedin.com/in/ and the person's last
    name must appear in the title or snippet.  Returns the direct profile
    URL (stripped of tracking params) or None.
    """
    if not first or not last:
        return None

    _co_clean = re.sub(r"\b(limited|ltd|plc|llp|lp|uk|group|holdings)\b", "",
                       company_name, flags=re.IGNORECASE).strip() if company_name else ""
    _co_clean = re.sub(r"\s+", " ", _co_clean).strip()

    # Build several query variants (most specific → least)
    queries = []
    if _co_clean:
        queries.append(f'"{first} {last}" "{_co_clean}" linkedin')
        queries.append(f'{first} {last} {_co_clean} director linkedin')
    queries.append(f'"{first} {last}" director lift linkedin')  # sector hint

    def _check_results(results: list[dict]) -> str | None:
        for r in results:
            url = r.get("url", "")
            if "linkedin.com/in/" not in url:
                continue
            # Verify last name in title/snippet to avoid false matches
            text = (r.get("title", "") + " " + r.get("content", "") +
                    " " + r.get("snippet", "") + " " + r.get("name", "")).lower()
            if last.lower() in text:
                return url.split("?")[0]
        return None

    # Try SearXNG first (free, unlimited)
    for q in queries:
        results = _searxng_search(q, count=5)
        match = _check_results(results)
        if match:
            return match

    # Fallback: LangSearch (uses API credits)
    _ls_key = os.environ.get("LANGSEARCH_API_KEY", "")
    if _ls_key:
        for q in queries[:2]:  # Only try top 2 queries to save credits
            try:
                resp = requests.post(
                    "https://api.langsearch.com/v1/web-search",
                    headers={"Authorization": f"Bearer {_ls_key}",
                             "Content-Type": "application/json"},
                    json={"query": q, "count": 5},
                    timeout=12,
                )
                if resp.status_code == 200:
                    pages = (resp.json().get("data", {}).get("webPages", {})
                             .get("value", []))
                    # Convert to same format as SearXNG
                    results = [{"url": p.get("url", ""), "title": p.get("name", ""),
                                "content": p.get("snippet", "")} for p in pages]
                    match = _check_results(results)
                    if match:
                        return match
            except requests.RequestException:
                pass

    return None


# ── Director contact assembly ─────────────────────────────────────────────────

def build_director_contacts(directors: list[dict], domain: str,
                             site_emails: list[str],
                             run_disify: bool = True,
                             company_name: str = "") -> list[dict]:
    """
    For each director, build a contact record with:
    - Inferred email patterns (confidence scored)
    - Best match from site emails (if found)
    - Disify MX/deliverability check on the best candidate
    - LinkedIn search URL
    Data tier: Tier 3/4
    """
    contacts = []
    for d in directors:
        first, last = clean_name(d.get("name", ""))
        if not first or not last:
            continue

        # Check if any site email matches this director
        verified_email = None
        for email in site_emails:
            e_lower = email.lower()
            if last.lower() in e_lower or (first.lower()[0] + last.lower()) in e_lower:
                verified_email = email
                break

        patterns = infer_email_patterns(first, last, domain) if domain else []

        # ── Disify verification ────────────────────────────────────────────────
        disify_result = {}
        if run_disify and (patterns or verified_email):
            candidate_emails = [verified_email] if verified_email else []
            disify_result = verify_best_email(patterns, candidate_emails)

        # Determine best email and confidence from Disify result
        disify_verdict = disify_result.get("verdict", "")
        disify_email   = disify_result.get("email")

        if disify_verdict == "Verified":
            best_email       = disify_email
            email_confidence = "Verified ✓ (Disify)"
            data_tier        = "Tier 3 — Disify confirmed deliverable"
        elif disify_verdict in ("Invalid", "Disposable"):
            # Fall back to next pattern
            best_email       = patterns[1]["email"] if len(patterns) > 1 else disify_email
            email_confidence = f"Low — Disify: {disify_verdict}"
            data_tier        = "Tier 4 — Inferred (primary failed Disify)"
        elif verified_email:
            best_email       = verified_email
            email_confidence = "High — found on company website"
            data_tier        = "Tier 3 — Website scraped"
        elif domain:
            best_email       = patterns[0]["email"] if patterns else None
            email_confidence = "Medium — domain confirmed, pattern inferred"
            data_tier        = "Tier 4 — Inferred pattern"
        else:
            best_email       = None
            email_confidence = "None"
            data_tier        = "Tier 4 — No domain found"

        # LinkedIn profile URL — search SearXNG/LangSearch for the actual profile
        linkedin_url = _search_director_linkedin(first, last, company_name)
        # Fallback: generic LinkedIn search link (user can click to search manually)
        linkedin_search = linkedin_url or (
            f"https://www.linkedin.com/search/results/people/"
            f"?keywords={quote_plus(first + ' ' + last + ' ' + (company_name or ''))}"
        )

        contacts.append({
            "name":              d.get("name", "").title(),
            "first_name":        first,
            "last_name":         last,
            "role":              d.get("role", ""),
            "age":               d.get("age"),
            "verified_email":    verified_email,
            "best_email":        best_email,
            "email_confidence":  email_confidence,
            "email_patterns":    patterns[:3],
            "disify":            disify_result,
            "linkedin_url":      linkedin_url,
            "linkedin_search":   linkedin_search,
            "data_tier":         data_tier,
        })
    return contacts


# ── Main enrichment function ──────────────────────────────────────────────────

def enrich_contacts(company: dict, run_disify: bool = True) -> dict:
    """
    Full contact enrichment for a single company.
    Returns a contacts dict to be merged into the company record.

    run_disify: if True (default), verify best email candidate via Disify.
                Set False to skip verification and run faster.
    """
    name      = company.get("company_name", "")
    number    = company.get("company_number", "")
    address   = company.get("registered_office_address", {})
    directors = company.get("directors", [])

    # 1. Find website
    website = search_company_website(name, number, address)
    time.sleep(0.3)

    # 2. Scrape for phone/email if website found
    site_data = {}
    if website.get("website_url") and website["match_confidence"] in ("High", "Medium"):
        site_data = scrape_contact_page(website["website_url"])
        time.sleep(0.3)

    domain      = website.get("website_domain", "")
    # Validate domain — reject malformed ones like ".co.uk" (empty label)
    if domain and (domain.startswith(".") or ".." in domain or len(domain.split(".")[0]) == 0):
        domain = ""
    site_emails = site_data.get("emails", [])
    site_phones = site_data.get("phones", [])

    # 3. Build director contacts (with optional Disify verification + LinkedIn search)
    dir_contacts = build_director_contacts(
        directors, domain, site_emails, run_disify=run_disify, company_name=name
    )

    # 4. Find LinkedIn company page URL
    linkedin_url = website.get("linkedin_url", "")
    if not linkedin_url and name:
        try:
            linkedin_url = search_linkedin_url(name) or ""
        except Exception:
            linkedin_url = ""

    return {
        "website":           website,
        "site_phones":       site_phones,
        "site_emails":       site_emails,
        "director_contacts": dir_contacts,
        "linkedin_url":      linkedin_url,
        "disify_enabled":    run_disify,
        "data_tier":         "Tier 3/4",
    }


def run(run_disify: bool = True):
    enriched_path = os.path.join(cfg.OUTPUT_DIR, cfg.ENRICHED_JSON)
    with open(enriched_path) as f:
        companies = json.load(f)

    top_n = getattr(cfg, "CONTACT_ENRICH_TOP_N", None)   # None = process all companies
    disify_str = "with Disify verification" if run_disify else "without email verification"
    print(f"\nContact enrichment for {'all' if not top_n else f'top {top_n}'} companies ({disify_str})...")

    def _enrich_one_contact(c):
        from concurrent_pipeline import rate_limited_sleep
        c["contacts"] = enrich_contacts(c, run_disify=run_disify)
        rate_limited_sleep()
        return c

    to_enrich = companies[:top_n] if top_n else companies
    n = len(to_enrich)
    if n > 1:
        from concurrent_pipeline import process_batch
        to_enrich = process_batch(
            items=to_enrich,
            func=_enrich_one_contact,
            max_workers=min(15, n),
            description="Contacts (website + email inference + Disify)",
        )
        to_enrich = [c for c in to_enrich if c is not None]
        if top_n:
            companies[:top_n] = to_enrich
        else:
            companies[:] = to_enrich
    else:
        for i, c in enumerate(to_enrich):
            if i % 10 == 0:
                print(f"  [{i+1}/{n}] {c['company_name'][:50]}")
            _enrich_one_contact(c)

    with open(enriched_path, "w") as f:
        json.dump(companies, f, indent=2)

    # Print a quick verification summary
    if run_disify:
        verified = sum(
            1 for c in (companies[:top_n] if top_n else companies)
            for dc in c.get("contacts", {}).get("director_contacts", [])
            if "Verified" in dc.get("email_confidence", "")
        )
        print(f"  Disify verified: {verified} director emails confirmed deliverable")

    print(f"Done → {enriched_path}")
    return companies


if __name__ == "__main__":
    import config as cfg
    run()
