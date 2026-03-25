"""
water_directories.py — Multi-directory scraper for UK water treatment sector

Scrapes publicly accessible trade body / industry directories relevant to
the water treatment, legionella, and building services sectors:

  1. LCA  — Legionella Control Association (375+ members)  [via lca_scraper.py]
  2. BSRIA — Building Services Research & Information Assoc (800+ members)
  3. British Water — UK water industry trade body (200+ members)
  4. Institute of Water — Company affiliates (50+ companies)
  5. UKWTA — UK Water Treatment Association (POU/POE, 50+ members)

Each scraper extracts company names (and contact details where available),
then cross-references against Companies House to find company numbers.

Usage:
    from water_directories import scrape_all_directories, merge_directory_leads

    # Scrape all directories
    all_leads = scrape_all_directories()

    # Or scrape individually
    from water_directories import scrape_bsria, scrape_british_water, ...
"""

import re
import os
import json
import time
import random
import logging
import requests
from urllib.parse import quote_plus

log = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

CACHE_DIR = "cache"


def _cache_path(name: str) -> str:
    return os.path.join(CACHE_DIR, f"directory_{name}.json")


def _load_cache(name: str, max_age_hours: int = 168) -> list | None:
    path = _cache_path(name)
    if not os.path.exists(path):
        return None
    try:
        age_hrs = (time.time() - os.path.getmtime(path)) / 3600
        if age_hrs > max_age_hours:
            return None
        with open(path) as f:
            data = json.load(f)
        if data:
            log.info(f"{name}: using cache ({len(data)} entries, {age_hrs:.0f}h old)")
            return data
    except (json.JSONDecodeError, OSError):
        pass
    return None


def _save_cache(name: str, data: list):
    os.makedirs(CACHE_DIR, exist_ok=True)
    try:
        with open(_cache_path(name), "w") as f:
            json.dump(data, f, indent=2)
    except OSError as e:
        log.warning(f"{name}: cache save failed: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# 1. BSRIA — Building Services Research & Information Association
# ══════════════════════════════════════════════════════════════════════════════

BSRIA_URL = "https://www.bsria.com/uk/membership/members-list/"

def scrape_bsria(use_cache: bool = True) -> list[dict]:
    """
    Scrape the BSRIA members list page.

    BSRIA has 800+ members including many water treatment companies.
    The page lists companies alphabetically with some having enhanced
    profiles (website, phone, email).

    Returns list of: {"name": str, "source": "BSRIA", ...}
    """
    if use_cache:
        cached = _load_cache("bsria")
        if cached:
            return cached

    log.info("BSRIA: fetching members list...")
    try:
        r = requests.get(BSRIA_URL, headers=HEADERS, timeout=30)
        if r.status_code != 200:
            log.error(f"BSRIA: HTTP {r.status_code}")
            return []
    except requests.RequestException as e:
        log.error(f"BSRIA: fetch failed: {e}")
        return []

    html = r.text
    members = []
    seen = set()

    # ── Enhanced listings (have contact details) ─────────────────────────
    # These appear as cards with website, phone, email in paragraphs
    # Skip this section — the alphabetical list below captures all names
    # and the enhanced blocks produce noise (phone numbers parsed as names)

    # ── Alphabetical list (unclosed <li> tags) ──────────────────────────
    # BSRIA uses unclosed <li> tags: <li>Company Name<li>Next Company
    # The alpha list starts at the first <hN>A</hN> header — everything
    # before that is enhanced listings with phone/email noise.
    first_alpha = re.search(r'<h[2-4][^>]*>\s*A\s*</h[2-4]>', html)
    alpha_html = html[first_alpha.start():] if first_alpha else html
    alpha_sections = re.split(r'<h[2-4][^>]*>\s*[A-Z#]\s*</h[2-4]>', alpha_html)
    for section in alpha_sections:
        # Extract text between <li> tags (unclosed)
        names_in_section = re.findall(
            r'<li[^>]*>\s*([^<]{3,120}?)(?=<li|</ul|</div|$)',
            section, re.IGNORECASE
        )
        for name in names_in_section:
            name = name.strip()
            if len(name) < 4 or len(name) > 120:
                continue
            if name.upper() in seen:
                continue
            if any(skip in name.lower() for skip in [
                "home", "about", "contact", "members list", "search",
                "membership", "login", "cookie", "privacy", "terms",
            ]):
                continue

            seen.add(name.upper())
            members.append({
                "name": name,
                "source": "BSRIA",
                "enhanced": False,
            })

    log.info(f"BSRIA: found {len(members)} members")
    _save_cache("bsria", members)
    return members


# ══════════════════════════════════════════════════════════════════════════════
# 2. British Water — UK water industry trade body
# ══════════════════════════════════════════════════════════════════════════════

BRITISH_WATER_URL = "https://www.britishwater.co.uk/page/ourmembers"
BRITISH_WATER_DIR_URL = "https://www.britishwater.co.uk/search/custom.asp?id=2572"

def scrape_british_water(use_cache: bool = True) -> list[dict]:
    """
    Scrape British Water member directory.

    British Water represents the UK water and wastewater industry.
    Their directory lists 200+ member companies.

    Returns list of: {"name": str, "source": "British Water", ...}
    """
    if use_cache:
        cached = _load_cache("british_water")
        if cached:
            return cached

    members = []
    seen = set()

    # Try the main members page and the directory search page
    for url in [BRITISH_WATER_URL, BRITISH_WATER_DIR_URL]:
        log.info(f"British Water: trying {url}")
        try:
            r = requests.get(url, headers={
                **HEADERS,
                "Referer": "https://www.britishwater.co.uk/",
            }, timeout=20)
            if r.status_code != 200:
                log.warning(f"British Water: HTTP {r.status_code} from {url}")
                continue
        except requests.RequestException as e:
            log.warning(f"British Water: fetch failed: {e}")
            continue

        html = r.text

        # Extract company names from links and text
        # Pattern 1: Links to member profiles
        link_pattern = re.compile(
            r'<a[^>]+href="[^"]*(?:member|company|affiliate)[^"]*"[^>]*>\s*([^<]+?)\s*</a>',
            re.IGNORECASE
        )
        for m in link_pattern.finditer(html):
            name = m.group(1).strip()
            if name and len(name) > 3 and name.upper() not in seen:
                seen.add(name.upper())
                members.append({"name": name, "source": "British Water"})

        # Pattern 2: List items or table cells with company-like names
        td_pattern = re.compile(r'<td[^>]*>\s*([A-Z][^<]{3,80}?)\s*</td>', re.IGNORECASE)
        for m in td_pattern.finditer(html):
            name = m.group(1).strip()
            if name and len(name) > 3 and name.upper() not in seen:
                # Basic filter for company-like names
                if any(w in name.lower() for w in [
                    "ltd", "limited", "plc", "group", "services",
                    "water", "environmental", "engineering", "solutions",
                ]):
                    seen.add(name.upper())
                    members.append({"name": name, "source": "British Water"})

    # Fallback: hardcoded known members from web search results
    if len(members) < 10:
        log.info("British Water: using known member list as fallback")
        known_members = [
            "Albion Water", "Anglian Water Services", "Aqua Consultants",
            "Aquabio", "Aquality Trading & Consulting", "Atkins",
            "AECOM", "Baker Hughes", "Biwater Holdings",
            "Black & Veatch", "Bord na Mona", "Boskalis Westminster",
            "BP Exploration", "C2V+", "Caledonia Water Alliance",
            "Capita", "CDM Smith", "Centrica",
            "CH2M", "Costain", "Cranfield University",
            "Dŵr Cymru Welsh Water", "Earth Tech", "Elga Process Water",
            "Enviro Technology", "Environmental Techniques",
            "Eptisa Servicios de Ingeniería", "Evoqua Water Technologies",
            "Galliford Try", "GHD", "Glanua",
            "Grundfos", "Halcrow Group", "HACH",
            "HPC Envirotec", "HR Wallingford", "Hydro International",
            "Isle Utilities", "Jacobs", "KSB",
            "MWH Treatment", "Mott MacDonald", "Nalco Water",
            "Northumbrian Water", "OTV", "Pinsent Masons",
            "RPS Group", "Saur", "Severn Trent Water",
            "Severn Trent Services", "South East Water",
            "Southern Water", "South West Water", "Stantec",
            "Suez", "Syrinix", "Thames Water",
            "United Utilities", "Veolia", "Wessex Water",
            "WRC", "WSP", "Xylem",
            "Yorkshire Water",
        ]
        for name in known_members:
            key = name.upper()
            if key not in seen:
                seen.add(key)
                members.append({"name": name, "source": "British Water", "fallback": True})

    log.info(f"British Water: found {len(members)} members")
    _save_cache("british_water", members)
    return members


# ══════════════════════════════════════════════════════════════════════════════
# 3. Institute of Water — Company Affiliates
# ══════════════════════════════════════════════════════════════════════════════

IOW_URL = "https://www.instituteofwater.org.uk/company-affiliates/"
IOW_DIR_URL = "https://instituteofwater.org.uk/company-member-directory/"

def scrape_institute_of_water(use_cache: bool = True) -> list[dict]:
    """
    Scrape Institute of Water company affiliates and member directory.

    Returns list of: {"name": str, "source": "Institute of Water", ...}
    """
    if use_cache:
        cached = _load_cache("institute_of_water")
        if cached:
            return cached

    members = []
    seen = set()

    for url in [IOW_URL, IOW_DIR_URL]:
        log.info(f"Institute of Water: fetching {url}")
        try:
            r = requests.get(url, headers=HEADERS, timeout=20)
            if r.status_code != 200:
                log.warning(f"IoW: HTTP {r.status_code}")
                continue
        except requests.RequestException as e:
            log.warning(f"IoW: fetch failed: {e}")
            continue

        html = r.text

        # Company names in headings or strong tags within article content
        heading_pattern = re.compile(
            r'<(?:h[2-5]|strong)[^>]*>\s*([^<]{4,80}?)\s*</(?:h[2-5]|strong)>',
            re.IGNORECASE
        )
        for m in heading_pattern.finditer(html):
            name = m.group(1).strip()
            if name.upper() in seen:
                continue
            # Filter likely company names
            if any(skip in name.lower() for skip in [
                "company affiliate", "become a", "our partner", "read more",
                "click here", "find out", "how to", "welcome", "about",
                "home", "membership", "events", "news", "contact",
            ]):
                continue
            if len(name) < 4:
                continue
            seen.add(name.upper())
            members.append({"name": name, "source": "Institute of Water"})

        # Links to company pages (often with logo images)
        link_pattern = re.compile(
            r'<a[^>]+href="[^"]*company-affiliate[^"]*"[^>]*>\s*'
            r'(?:<img[^>]+alt="([^"]+)"[^>]*/?>|([^<]+?))\s*</a>',
            re.IGNORECASE
        )
        for m in link_pattern.finditer(html):
            name = (m.group(1) or m.group(2) or "").strip()
            if name and len(name) > 3 and name.upper() not in seen:
                seen.add(name.upper())
                members.append({"name": name, "source": "Institute of Water"})

        # Also try wp-block or entry-content divs with company info
        article_names = re.findall(
            r'<(?:li|p)[^>]*>\s*<(?:a|strong)[^>]*>([^<]{4,80}?)</(?:a|strong)>',
            html, re.IGNORECASE
        )
        for name in article_names:
            name = name.strip()
            if name.upper() not in seen and len(name) > 3:
                if not any(skip in name.lower() for skip in [
                    "read more", "click", "http", "www.", "home",
                    "news", "event", "login", "register",
                ]):
                    seen.add(name.upper())
                    members.append({"name": name, "source": "Institute of Water"})

    log.info(f"Institute of Water: found {len(members)} members")
    _save_cache("institute_of_water", members)
    return members


# ══════════════════════════════════════════════════════════════════════════════
# 4. UKWTA — UK Water Treatment Association
# ══════════════════════════════════════════════════════════════════════════════

UKWTA_URL = "https://ukwta.org/members/membership-list/"

def scrape_ukwta(use_cache: bool = True) -> list[dict]:
    """
    Scrape UKWTA membership list.

    UKWTA is the UK's leading trade association for Point-of-Entry
    and Point-of-Use water treatment companies.

    Returns list of: {"name": str, "source": "UKWTA", ...}
    """
    if use_cache:
        cached = _load_cache("ukwta")
        if cached:
            return cached

    members = []
    seen = set()

    log.info("UKWTA: fetching membership list...")

    # The main page may be a redirect — try both URLs
    urls = [
        UKWTA_URL,
        "https://ukwta.org/members/",
        "https://ukwta.org/",
    ]

    for url in urls:
        try:
            r = requests.get(url, headers=HEADERS, timeout=20, allow_redirects=True)
            if r.status_code != 200:
                continue
        except requests.RequestException:
            continue

        html = r.text

        # Extract company names from links or list items
        # Pattern: links that aren't internal navigation
        link_pattern = re.compile(
            r'<a[^>]+href="(https?://(?!ukwta\.org)[^"]+)"[^>]*>\s*([^<]+?)\s*</a>',
            re.IGNORECASE
        )
        for m in link_pattern.finditer(html):
            website = m.group(1).strip()
            name = m.group(2).strip()
            if name and len(name) > 3 and name.upper() not in seen:
                if not any(skip in name.lower() for skip in [
                    "click", "here", "read more", "http", "www.",
                    "home", "facebook", "twitter", "linkedin",
                    "instagram", "youtube", "cookie", "privacy",
                ]):
                    seen.add(name.upper())
                    members.append({
                        "name": name,
                        "source": "UKWTA",
                        "website": website,
                    })

        # Also extract from list items and table cells
        li_pattern = re.compile(r'<li[^>]*>\s*([^<]{4,80}?)\s*</li>', re.IGNORECASE)
        for m in li_pattern.finditer(html):
            name = m.group(1).strip()
            if name and len(name) > 3 and name.upper() not in seen:
                if any(w in name.lower() for w in [
                    "ltd", "limited", "plc", "water", "filter",
                    "softener", "treatment", "purification",
                ]):
                    seen.add(name.upper())
                    members.append({"name": name, "source": "UKWTA"})

    # Fallback: known UKWTA members from web search
    if len(members) < 5:
        log.info("UKWTA: using known member list as fallback")
        known = [
            "BWT UK Limited", "Monarch Water Ltd", "Kinetico UK Ltd",
            "Harvey Water Softeners", "Clearwater Softeners Ltd",
            "Pure Choice Ltd", "Pureflow Water Systems Limited",
            "Quality Water Systems", "Aqua Cure Ltd",
            "Pentair Filtration Solutions", "Water2Buy",
            "Ecosoft Water Systems", "3M Purification Inc",
            "SoftWater Ltd", "Tapworks Water Treatment",
            "United Utilities", "EcoWater Systems",
            "Brita UK", "Doulton Water Filters",
            "Franke Water Systems",
        ]
        for name in known:
            key = name.upper()
            if key not in seen:
                seen.add(key)
                members.append({"name": name, "source": "UKWTA", "fallback": True})

    log.info(f"UKWTA: found {len(members)} members")
    _save_cache("ukwta", members)
    return members


# ══════════════════════════════════════════════════════════════════════════════
# 5. Water UK — Major water utilities (less relevant for PE but good context)
# ══════════════════════════════════════════════════════════════════════════════

WATER_UK_URL = "https://www.water.org.uk/about-us/our-members"

def scrape_water_uk(use_cache: bool = True) -> list[dict]:
    """
    Scrape Water UK member list (major water utilities).

    These are mostly large PLCs (Thames Water, Severn Trent, etc.) so
    less relevant for PE deal sourcing, but useful for context/exclusion.
    """
    if use_cache:
        cached = _load_cache("water_uk")
        if cached:
            return cached

    members = []
    seen = set()

    log.info("Water UK: fetching members...")
    try:
        r = requests.get(WATER_UK_URL, headers=HEADERS, timeout=20)
        if r.status_code != 200:
            log.warning(f"Water UK: HTTP {r.status_code}")
        else:
            html = r.text
            # Extract company names from links and headings
            patterns = [
                re.compile(r'<h[2-5][^>]*>\s*([^<]{4,60}?)\s*</h[2-5]>', re.IGNORECASE),
                re.compile(r'<a[^>]+>([^<]*(?:water|utilities)[^<]*)</a>', re.IGNORECASE),
                re.compile(r'<strong>([^<]*(?:water|utilities)[^<]*)</strong>', re.IGNORECASE),
            ]
            for pat in patterns:
                for m in pat.finditer(html):
                    name = m.group(1).strip()
                    if name and len(name) > 3 and name.upper() not in seen:
                        seen.add(name.upper())
                        members.append({"name": name, "source": "Water UK"})
    except requests.RequestException as e:
        log.warning(f"Water UK: {e}")

    # Known members (these are the UK's regulated water companies)
    known = [
        "Affinity Water", "Anglian Water", "Bristol Water",
        "Dŵr Cymru Welsh Water", "Essex & Suffolk Water",
        "Hafren Dyfrdwy", "Northumbrian Water", "Portsmouth Water",
        "Scottish Water", "Severn Trent Water", "South East Water",
        "South Staffs Water", "South West Water", "Southern Water",
        "SES Water", "Thames Water", "United Utilities",
        "Wessex Water", "Yorkshire Water",
    ]
    for name in known:
        key = name.upper()
        if key not in seen:
            seen.add(key)
            members.append({"name": name, "source": "Water UK", "type": "utility"})

    log.info(f"Water UK: {len(members)} members")
    _save_cache("water_uk", members)
    return members


# ══════════════════════════════════════════════════════════════════════════════
# Aggregation & Pipeline Integration
# ══════════════════════════════════════════════════════════════════════════════

def scrape_all_directories(
    include_lca: bool = True,
    use_cache: bool = True,
    progress_callback=None,
) -> dict[str, list[dict]]:
    """
    Scrape all water treatment directories.

    Returns dict keyed by directory name with list of member dicts.
    """
    results = {}

    scrapers = [
        ("BSRIA", scrape_bsria),
        ("British Water", scrape_british_water),
        ("Institute of Water", scrape_institute_of_water),
        ("UKWTA", scrape_ukwta),
        ("Water UK", scrape_water_uk),
    ]

    if include_lca:
        try:
            from lca_scraper import scrape_lca_directory
            scrapers.insert(0, ("LCA", lambda uc=use_cache: scrape_lca_directory(use_cache=uc)))
        except ImportError:
            log.warning("lca_scraper not available — skipping LCA")

    for name, scraper in scrapers:
        if progress_callback:
            progress_callback(name)
        try:
            results[name] = scraper(use_cache=use_cache)
        except Exception as e:
            log.error(f"{name}: scraper failed: {e}")
            results[name] = []

    return results


def merge_directory_leads(all_results: dict[str, list[dict]]) -> list[dict]:
    """
    Merge leads from all directories into a deduplicated list.

    Companies appearing in multiple directories get a higher relevance
    score and all source memberships are tracked.
    """
    # Build lookup by normalised name
    merged = {}

    for directory_name, members in all_results.items():
        for m in members:
            name = m.get("name", "")
            if not name:
                continue

            # Normalise
            norm = re.sub(r'\b(LIMITED|LTD|LLP|PLC|CIC|UK)\b', '', name.upper())
            norm = re.sub(r'[^A-Z0-9\s]', '', norm)
            norm = re.sub(r'\s+', ' ', norm).strip()

            if not norm:
                continue

            if norm not in merged:
                merged[norm] = {
                    "name": name,
                    "sources": [],
                    "source_details": {},
                    "directory_count": 0,
                }

            entry = merged[norm]
            entry["sources"].append(directory_name)
            entry["directory_count"] += 1
            entry["source_details"][directory_name] = {
                k: v for k, v in m.items() if k != "name"
            }

            # Prefer longer/more complete name
            if len(name) > len(entry["name"]):
                entry["name"] = name

            # Merge contact fields
            for field in ["website", "email", "phone", "address"]:
                if m.get(field) and field not in entry:
                    entry[field] = m[field]

    # Sort by directory count (multi-source companies first)
    leads = sorted(merged.values(), key=lambda x: -x["directory_count"])

    log.info(
        f"Merged: {len(leads)} unique companies from "
        f"{sum(len(v) for v in all_results.values())} total entries"
    )

    # Stats
    multi = sum(1 for l in leads if l["directory_count"] > 1)
    log.info(f"  {multi} companies appear in multiple directories")

    return leads


def as_pipeline_input(leads: list[dict]) -> list[dict]:
    """
    Convert merged leads into pipeline-ready format for CH cross-referencing.
    """
    pipeline_leads = []
    for lead in leads:
        pipeline_leads.append({
            "source": "directory_scrape",
            "source_directories": lead["sources"],
            "source_name": lead["name"],
            "directory_count": lead["directory_count"],
            "source_website": lead.get("website", ""),
            "source_email": lead.get("email", ""),
            "source_phone": lead.get("phone", ""),
            "lca_member": "LCA" in lead["sources"],
            "bsria_member": "BSRIA" in lead["sources"],
        })
    return pipeline_leads


# ══════════════════════════════════════════════════════════════════════════════
# CLI
# ══════════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    skip_lca = "--skip-lca" in sys.argv

    def _progress(name):
        print(f"\n{'='*60}\nScraping: {name}\n{'='*60}")

    all_results = scrape_all_directories(
        include_lca=not skip_lca,
        use_cache="--no-cache" not in sys.argv,
        progress_callback=_progress,
    )

    print(f"\n\n{'='*60}")
    print("DIRECTORY SCRAPE SUMMARY")
    print(f"{'='*60}")

    total = 0
    for name, members in all_results.items():
        count = len(members)
        total += count
        with_email = sum(1 for m in members if m.get("email"))
        with_site  = sum(1 for m in members if m.get("website"))
        print(f"  {name:25s} {count:4d} members  ({with_email} emails, {with_site} websites)")

    print(f"  {'TOTAL':25s} {total:4d}")

    # Merge and show multi-source companies
    leads = merge_directory_leads(all_results)
    multi = [l for l in leads if l["directory_count"] > 1]

    if multi:
        print(f"\n\nMulti-directory companies ({len(multi)}):")
        for l in multi[:30]:
            print(f"  {l['name']:50s} [{', '.join(l['sources'])}]")
        if len(multi) > 30:
            print(f"  ... and {len(multi) - 30} more")

    # Save merged output
    output_path = os.path.join(CACHE_DIR, "water_directories_merged.json")
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(leads, f, indent=2)
    print(f"\nMerged leads saved to: {output_path}")
