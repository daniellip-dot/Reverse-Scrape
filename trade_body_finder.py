"""
trade_body_finder.py — UK trade body discovery + member scraping

AUTO mode:
  1. Web search for "[sector] UK trade body" / "trade association"
  2. Identify trade bodies with scrapeable member directories
  3. Scrape member names from directory pages
  4. Cross-reference each name against Companies House to get company numbers

KNOWN mode:
  Use pre-configured trade body definitions (KNOWN_BODIES dict)
  with known member directory URLs and scrape patterns.
"""

import re
import time
import json
import requests
from urllib.parse import urlparse, urljoin, quote_plus

# ── Known trade bodies (hardcoded for speed when sector match is known) ────────

KNOWN_BODIES = {
    "LEIA": {
        "name": "Lift and Escalator Industry Association",
        "url": "https://www.leia.co.uk/memberlist/",
        "scrape_type": "table_rows",
        "note": "Primary UK trade body for lifts, escalators, and related services",
    },
    "NICEIC": {
        "name": "NICEIC Electrical Contractors Register",
        "url": "https://www.niceic.com/find-a-contractor",
        "scrape_type": "search_api",
        "note": "National Inspection Council for Electrical Installation Contracting",
    },
    "BAFE": {
        "name": "British Approvals for Fire Equipment",
        "url": "https://www.bafe.org.uk/find-a-company",
        "scrape_type": "directory_page",
        "note": "Fire safety systems approval body",
    },
    "FIA": {
        "name": "Fire Industry Association",
        "url": "https://www.fia.uk.com/find-a-member.html",
        "scrape_type": "directory_page",
        "note": "UK trade body for fire safety industry",
    },
    "BCC": {
        "name": "British Cleaning Council",
        "url": "https://www.britishcleaningcouncil.org/members/",
        "scrape_type": "directory_page",
        "note": "Cleaning and hygiene sector trade body",
    },
    "ESA": {
        "name": "Environmental Services Association",
        "url": "https://www.esauk.org/members",
        "scrape_type": "directory_page",
        "note": "Waste management and environmental services",
    },
    "CHAS": {
        "name": "Contractors Health and Safety Assessment Scheme",
        "url": "https://www.chas.co.uk/find-a-contractor",
        "scrape_type": "search_api",
        "note": "Health and safety accreditation",
    },
    "LCA": {
        "name": "Legionella Control Association",
        "url": "https://www.legionellacontrol.org.uk/directory/",
        "scrape_type": "custom_lca",
        "note": "Primary UK trade body for legionella water treatment — "
                "300+ audited members. Use lca_scraper.py for full scrape.",
    },
    "WMSOC": {
        "name": "Water Management Society",
        "url": "https://www.wmsoc.org.uk/",
        "scrape_type": "directory_page",
        "note": "Professional body for water management, training & qualifications",
    },
}

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

CH_BASE = "https://api.company-information.service.gov.uk"


# ── AUTO mode: discover trade bodies via web search ───────────────────────────

def _web_search_duckduckgo(query, max_results=10):
    """Search DuckDuckGo HTML for results (no API key needed)."""
    url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
    try:
        r = requests.get(url, headers=HEADERS, timeout=12)
        if r.status_code != 200:
            return []
        results = []
        links = re.findall(
            r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.+?)</a>',
            r.text, re.DOTALL
        )
        for href, title_html in links[:max_results]:
            title = re.sub(r'<[^>]+>', '', title_html).strip()
            actual = re.search(r'uddg=([^&]+)', href)
            if actual:
                from urllib.parse import unquote
                href = unquote(actual.group(1))
            results.append({"url": href, "title": title})
        return results
    except Exception:
        return []


def _is_trade_body_url(url, title):
    """Heuristic: is this URL likely a trade body / industry association?"""
    signals = [
        "association", "trade body", "trade association", "industry body",
        "member directory", "find a member", "our members",
        "federation", "institute", "council", "society",
        "guild", "chartered", "register", "accreditation",
        "approved", "certified", "professional body",
        "industry group", "sector body", "regulatory body",
    ]
    text = (url + " " + title).lower()
    if not any(s in text for s in signals):
        return False
    skip = ["wikipedia", "gov.uk", "linkedin", "facebook", "twitter",
            "youtube", "reddit", "quora", "bbc.co.uk", "theguardian",
            "amazon", "ebay", "indeed", "glassdoor", "reed.co.uk"]
    return not any(s in url.lower() for s in skip)


def _has_member_directory(url):
    """Check if a trade body website has a scrapeable member directory."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=10, allow_redirects=True)
        if r.status_code != 200:
            return False, None
        text = r.text.lower()
        dir_patterns = [
            "member-directory", "member directory", "find-a-member",
            "find a member", "our-members", "our members",
            "members-list", "members list", "find-a-contractor",
            "find a contractor", "member-search", "member search",
            "approved-contractors", "find-an-installer",
        ]
        for pattern in dir_patterns:
            if pattern in text:
                escaped = re.escape(pattern).replace(r"\ ", r"[-_ ]?")
                link_match = re.search(
                    r'href=["\']([^"\']*' + escaped + r'[^"\']*)["\']',
                    r.text, re.IGNORECASE
                )
                if link_match:
                    dir_url = urljoin(url, link_match.group(1))
                    return True, dir_url
                return True, url
        return False, None
    except Exception:
        return False, None


def find_trade_bodies(sector, max_bodies=3):
    """
    AUTO mode: discover trade bodies for ANY sector via web search.

    Uses multiple search strategies to find relevant trade/industry bodies:
    1. Direct trade body search ("[sector] UK trade association")
    2. Member directory search ("[sector] member directory UK")
    3. Accreditation body search ("[sector] accredited companies UK")
    4. Professional body search ("[sector] professional body UK members")

    For each candidate, visits the site to check for a scrapeable member directory.
    Returns list of dicts: {name, url, source, discoverable, member_count_est}
    """
    results = []

    # Strip common filler words to get the core sector
    sector_clean = re.sub(r'\b(uk|services|companies|limited|sector|industry)\b',
                          '', sector.lower(), flags=re.IGNORECASE).strip()

    # Multiple search strategies for maximum coverage across novel sectors
    queries = [
        f'"{sector_clean}" UK trade association members',
        f'"{sector_clean}" trade body member directory UK',
        f'"{sector_clean}" industry association UK find a member',
        f'"{sector_clean}" professional body UK member list',
        f'"{sector_clean}" accreditation scheme approved companies UK',
        f'"{sector_clean}" federation UK members directory',
    ]

    seen_domains = set()

    for query in queries:
        if len(results) >= max_bodies:
            break

        search_results = _web_search_duckduckgo(query, max_results=8)
        time.sleep(0.5)

        for sr in search_results:
            if len(results) >= max_bodies:
                break

            url = sr["url"]
            title = sr["title"]
            domain = urlparse(url).netloc.replace("www.", "")

            if domain in seen_domains:
                continue
            seen_domains.add(domain)

            if not _is_trade_body_url(url, title):
                continue

            # Visit the site and look for a member directory
            has_dir, dir_url = _has_member_directory(url)

            # Even if no explicit member directory link found, check if the
            # page itself contains company names (some bodies list members
            # directly on their homepage or /members page)
            if not has_dir:
                # Try common member page URLs
                for suffix in ["/members", "/memberlist", "/our-members",
                               "/member-directory", "/find-a-member",
                               "/approved-contractors", "/member-list"]:
                    try:
                        test_url = url.rstrip("/") + suffix
                        tr = requests.get(test_url, headers=HEADERS, timeout=8)
                        if tr.status_code == 200 and len(tr.text) > 5000:
                            # Check if page has enough content to be a real directory
                            test_names = _extract_company_names_from_html(tr.text)
                            if len(test_names) >= 5:
                                has_dir = True
                                dir_url = test_url
                                break
                    except Exception:
                        continue

            body = {
                "name": title[:80],
                "url": dir_url or url,
                "source": "web search (AUTO)",
                "discoverable": has_dir,
                "member_count_est": None,
            }
            results.append(body)

    return results


# ── Member scraping from directory pages ──────────────────────────────────────

def _extract_company_names_from_html(html_text):
    """Extract probable company names from a member directory HTML page."""
    names = set()

    # Strategy A: Table rows — many trade bodies use <tr><td>Company Name</td>... format
    # e.g. LEIA: <tr><td>Alimak Group UK Limited</td><td><i class="fa fa-mobile"...
    table_names = re.findall(
        r'<tr>\s*<td>\s*([^<]{3,100}?)\s*</td>\s*<td>',
        html_text, re.DOTALL
    )
    for tn in table_names:
        clean = re.sub(r'&#\d+;', '&', tn).strip()
        if len(clean) > 3 and not clean.startswith('<'):
            names.add(clean)

    # Strategy B: List items with company-like names
    list_names = re.findall(
        r'<li[^>]*>\s*(?:<[^>]+>)*\s*([^<]{5,100}?(?:Ltd|Limited|LLP|PLC|Group|Co\.?|Services))\s*(?:</[^>]+>)*\s*</li>',
        html_text, re.IGNORECASE
    )
    for ln in list_names:
        names.add(ln.strip())

    # Strategy C: Standard patterns (headings, links, bold text)
    patterns = [
        r'class="[^"]*(?:member|company|org)[^"]*name[^"]*"[^>]*>([^<]+)</\w+>',
        r'class="[^"]*name[^"]*"[^>]*>([^<]+?(?:Ltd|Limited|LLP|PLC|Group|Services|Solutions)[^<]*)</\w+>',
        r'<(?:h[2-5]|strong|b)[^>]*>([^<]+?(?:Ltd|Limited|LLP|PLC|plc)[^<]*)</(?:h[2-5]|strong|b)>',
        r'<a[^>]+>([^<]+?(?:Ltd|Limited|LLP|PLC|plc|Group)[^<]*)</a>',
    ]

    for pattern in patterns:
        matches = re.findall(pattern, html_text, re.IGNORECASE)
        for m in matches:
            name = m.strip()
            if len(name) > 3 and len(name) < 120:
                skip_words = ["cookie", "privacy", "terms", "login", "register",
                              "contact us", "about us", "home", "search", "menu"]
                if not any(sw in name.lower() for sw in skip_words):
                    names.add(name)

    # Structured data (JSON-LD)
    json_ld = re.findall(r'<script[^>]+type="application/ld\+json"[^>]*>(.*?)</script>',
                         html_text, re.DOTALL)
    for block in json_ld:
        try:
            data = json.loads(block)
            if isinstance(data, list):
                for item in data:
                    if isinstance(item, dict) and item.get("name"):
                        names.add(item["name"])
            elif isinstance(data, dict) and data.get("name"):
                names.add(data["name"])
        except (json.JSONDecodeError, ValueError):
            pass

    return list(names)


def _ch_search_company(name, api_key):
    """Search Companies House for a company name, return best match."""
    try:
        from api_keys import get_auth
        auth = get_auth()
    except ImportError:
        auth = (api_key, "") if api_key else ("", "")

    try:
        r = requests.get(
            f"{CH_BASE}/search/companies",
            params={"q": name, "items_per_page": 3},
            auth=auth,
            timeout=10,
        )
        if r.status_code != 200:
            return None

        items = r.json().get("items", [])
        if not items:
            return None

        name_clean = re.sub(r'\b(ltd|limited|llp|plc|group)\b', '', name.lower()).strip()
        for item in items:
            item_clean = re.sub(r'\b(ltd|limited|llp|plc|group)\b', '', item.get("title", "").lower()).strip()
            name_words = set(name_clean.split())
            item_words = set(item_clean.split())
            if name_words and item_words:
                overlap = len(name_words & item_words) / max(len(name_words), len(item_words))
                if overlap >= 0.5:
                    return {
                        "company_number": item.get("company_number", ""),
                        "company_name": item.get("title", ""),
                        "company_status": item.get("company_status", ""),
                        "company_type": item.get("company_type", ""),
                        "registered_office_address": item.get("registered_office_address", {}),
                        "sic_codes": item.get("sic_codes", []),
                        "source": "trade_body_member",
                    }
        return None
    except Exception:
        return None


def discover_members_from_url(url, api_key=None, max_pages=3):
    """
    Scrape a member directory URL for company names, then cross-reference
    each against Companies House.
    """
    all_names = set()

    try:
        r = requests.get(url, headers=HEADERS, timeout=15, allow_redirects=True)
        if r.status_code == 200:
            names = _extract_company_names_from_html(r.text)
            all_names.update(names)

            # Pagination
            page_links = re.findall(
                r'href=["\']([^"\']+(?:page|p)=?(\d+)[^"\']*)["\']',
                r.text, re.IGNORECASE
            )
            pages_scraped = 1
            seen_urls = {url}
            for link, page_num in page_links[:max_pages]:
                page_url = urljoin(url, link)
                if page_url in seen_urls or pages_scraped >= max_pages:
                    continue
                seen_urls.add(page_url)
                time.sleep(0.5)
                try:
                    r2 = requests.get(page_url, headers=HEADERS, timeout=12)
                    if r2.status_code == 200:
                        more_names = _extract_company_names_from_html(r2.text)
                        all_names.update(more_names)
                        pages_scraped += 1
                except Exception:
                    pass
    except Exception as e:
        print(f"  Failed to scrape {url}: {e}")
        return []

    if not all_names:
        return []

    print(f"  Found {len(all_names)} potential company names on directory page")

    companies = []
    for name in sorted(all_names):
        result = _ch_search_company(name, api_key)
        if result:
            companies.append(result)
        time.sleep(0.2)

    print(f"  Matched {len(companies)}/{len(all_names)} names against Companies House")
    return companies


def discover_from_trade_body(body, api_key=None):
    """Scrape a trade body's member directory and return CH-matched companies."""
    name = body.get("name", "Unknown")
    url = body.get("url", "")

    if not url:
        print(f"  No URL for {name}")
        return []

    print(f"\n  Scraping members from: {name}")
    print(f"  URL: {url}")

    companies = discover_members_from_url(url, api_key)

    if companies:
        print(f"  {len(companies)} companies matched from {name}")
    else:
        print(f"  No companies matched from {name}")

    return companies


def find_members(sector, limit=1000):
    """Legacy entry point."""
    bodies = find_trade_bodies(sector, max_bodies=3)
    all_companies = []
    for body in bodies:
        if body.get("discoverable"):
            companies = discover_from_trade_body(body)
            all_companies.extend(companies)
            if len(all_companies) >= limit:
                break
    return all_companies[:limit]
