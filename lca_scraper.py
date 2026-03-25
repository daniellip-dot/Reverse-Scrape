"""
lca_scraper.py — Legionella Control Association directory scraper

Scrapes the LCA member directory (legionellacontrol.org.uk) to build
a curated list of verified legionella/water treatment companies with:
  - Company name, address, phone, email, website
  - Services offered, regions covered
  - Accreditations (ISO certs, etc.)
  - LCA membership number & certificate validity

This provides a high-quality, pre-vetted lead list for the water treatment
sector pipeline — every company listed is an audited, registered LCA member.

Usage:
    from lca_scraper import scrape_lca_directory, match_lca_to_pipeline

    # Scrape all ~300+ LCA members
    members = scrape_lca_directory()

    # Match against pipeline companies (by name)
    matched = match_lca_to_pipeline(members, pipeline_companies)
"""

import re
import os
import json
import time
import random
import logging
import requests
from urllib.parse import quote_plus, unquote_plus

log = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}

LCA_DIR_URL = "https://www.legionellacontrol.org.uk/directory/"
LCA_COMPANY_URL = "https://www.legionellacontrol.org.uk/company/?name={}"
CACHE_FILE = "cache/lca_directory.json"


# ── Directory listing: get all member names + profile URLs ───────────────────

def _fetch_directory_page() -> str:
    """Fetch the main LCA directory page HTML."""
    try:
        r = requests.get(LCA_DIR_URL, headers=HEADERS, timeout=30)
        if r.status_code == 200:
            return r.text
    except requests.RequestException as e:
        log.error(f"Failed to fetch LCA directory: {e}")
    return ""


def get_member_list() -> list[dict]:
    """
    Parse the LCA directory page to extract all member company names and
    profile URLs.

    Returns list of: {"name": str, "profile_url": str}
    """
    html = _fetch_directory_page()
    if not html:
        return []

    # Links to company profiles follow this pattern:
    # <a href="https://www.legionellacontrol.org.uk/company/?name=...">Company Name</a>
    pattern = re.compile(
        r'<a\s+href="(https?://www\.legionellacontrol\.org\.uk/company/\?name=[^"]+)"'
        r'[^>]*>\s*([^<]+?)\s*</a>',
        re.IGNORECASE
    )

    members = []
    seen = set()
    for match in pattern.finditer(html):
        url = match.group(1).strip()
        name = match.group(2).strip()
        # Deduplicate
        key = name.upper()
        if key not in seen and name:
            seen.add(key)
            members.append({"name": name, "profile_url": url})

    log.info(f"LCA directory: found {len(members)} member companies")
    return members


# ── Individual company profile scraping ──────────────────────────────────────

def _fetch_profile(url: str) -> str:
    """Fetch a single company profile page."""
    try:
        r = requests.get(url, headers=HEADERS, timeout=20)
        if r.status_code == 200:
            return r.text
    except requests.RequestException as e:
        log.warning(f"Failed to fetch profile {url}: {e}")
    return ""


def _extract_field(html: str, label_pattern: str) -> str:
    """Extract a field value that follows a <strong>Label:</strong> pattern."""
    m = re.search(
        label_pattern + r'[:\s]*</strong>\s*(.*?)(?:<br|</p|</div|<strong)',
        html, re.IGNORECASE | re.DOTALL
    )
    if m:
        val = re.sub(r'<[^>]+>', '', m.group(1)).strip()
        return val
    return ""


def _extract_link(html: str, protocol: str) -> str:
    """Extract href from <a href="protocol:...">."""
    m = re.search(r'<a\s+href="' + protocol + r':([^"]+)"', html, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return ""


def _extract_website(html: str) -> str:
    """Extract the company website URL from profile page."""
    # Look for a link that isn't to legionellacontrol.org.uk itself
    urls = re.findall(
        r'<a\s+href="(https?://[^"]+)"[^>]*>',
        html, re.IGNORECASE
    )
    for url in urls:
        url_lower = url.lower()
        if "legionellacontrol.org.uk" in url_lower:
            continue
        if "linkedin.com" in url_lower or "twitter.com" in url_lower:
            continue
        if "facebook.com" in url_lower or "youtube.com" in url_lower:
            continue
        if any(ext in url_lower for ext in ['.pdf', '.jpg', '.png', '.gif']):
            continue
        # Likely the company website
        return url
    return ""


def _extract_phone(html: str) -> str:
    """Extract phone number from tel: links."""
    m = re.search(r'<a\s+href="tel:([^"]+)"[^>]*>([^<]+)</a>', html, re.IGNORECASE)
    if m:
        return m.group(2).strip()
    return ""


def _extract_email(html: str) -> str:
    """Extract email from mailto: links."""
    m = re.search(r'<a\s+href="mailto:([^"]+)"', html, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return ""


def _extract_address(html: str) -> str:
    """Try to extract address — usually in a specific section or near company name."""
    # Look for common address patterns with UK postcode
    m = re.search(
        r'(?:Address|Location|Registered)[:\s]*</strong>\s*([^<]+)',
        html, re.IGNORECASE
    )
    if m:
        return m.group(1).strip()

    # Fallback: find UK postcode pattern in text blocks
    blocks = re.findall(r'<p[^>]*>([^<]+?[A-Z]{1,2}\d{1,2}\s?\d[A-Z]{2}[^<]*)</p>', html, re.IGNORECASE)
    if blocks:
        return blocks[0].strip()

    return ""


def _extract_services(html: str) -> list[str]:
    """Extract service categories from profile."""
    services = []

    # Common LCA service category labels
    service_keywords = [
        "Risk Assessment", "Water Treatment", "Monitoring", "Inspection",
        "Cleaning", "Disinfection", "Training", "Consultancy",
        "Plant and Equipment", "Legionella Monitoring", "Sampling",
        "Laboratory", "Design", "Supply", "Installation", "Servicing",
        "Hot and Cold Water", "Evaporative Cooling", "Process Systems",
        "Healthcare", "Domestic", "TMV",
    ]

    text = re.sub(r'<[^>]+>', ' ', html)
    for kw in service_keywords:
        if re.search(r'\b' + re.escape(kw) + r'\b', text, re.IGNORECASE):
            services.append(kw)

    return list(set(services))


def _extract_regions(html: str) -> list[str]:
    """Extract regions covered from profile."""
    regions = []
    region_names = [
        "North East", "North West", "Yorkshire", "Humberside",
        "East Midlands", "West Midlands", "Eastern Region", "London",
        "South East", "South West", "Wales", "Scotland",
        "Northern Ireland", "Eire", "Channel Islands", "Rest of the World",
        "Isle of Man", "All UK",
    ]

    text = re.sub(r'<[^>]+>', ' ', html)
    for region in region_names:
        if region.lower() in text.lower():
            regions.append(region)

    return regions


def _extract_accreditations(html: str) -> list[str]:
    """Extract accreditations/certifications mentioned on profile."""
    accreds = []
    accred_patterns = [
        (r"ISO\s*9001",    "ISO 9001"),
        (r"ISO\s*14001",   "ISO 14001"),
        (r"ISO\s*45001",   "ISO 45001"),
        (r"ISO\s*17025",   "ISO 17025"),
        (r"ISO\s*17020",   "ISO 17020"),
        (r"UKAS",          "UKAS"),
        (r"CHAS",          "CHAS"),
        (r"Safe\s*Contractor", "SafeContractor"),
        (r"Constructionline", "Constructionline"),
        (r"Cyber\s*Essentials", "Cyber Essentials"),
        (r"TrustMark",     "TrustMark"),
    ]

    text = re.sub(r'<[^>]+>', ' ', html)
    for pattern, label in accred_patterns:
        if re.search(pattern, text, re.IGNORECASE):
            accreds.append(label)

    return accreds


def _extract_cert_valid(html: str) -> str:
    """Extract certificate validity date."""
    m = re.search(r'Certificate\s+Valid[:\s]*([^<]+)', html, re.IGNORECASE)
    if m:
        return m.group(1).strip().rstrip('.')
    return ""


def _extract_company_number(html: str) -> str:
    """Extract LCA membership/company number."""
    m = re.search(r'(?:Company|Membership|Registration)\s*(?:No|Number|#)[:\s]*([^<\s]+)', html, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return ""


def _extract_staff_count(html: str) -> str:
    """Extract staff count if mentioned."""
    m = re.search(r'(\d+)\+?\s*(?:members of staff|staff|employees)', html, re.IGNORECASE)
    if m:
        return m.group(1).strip()
    return ""


def scrape_company_profile(name: str, profile_url: str) -> dict:
    """
    Scrape a single LCA company profile page and extract all available data.

    Returns dict with: name, address, phone, email, website, services,
    regions, accreditations, cert_valid, lca_number, staff_count
    """
    html = _fetch_profile(profile_url)
    if not html:
        return {"name": name, "profile_url": profile_url, "scrape_error": True}

    return {
        "name":           name,
        "profile_url":    profile_url,
        "address":        _extract_address(html),
        "phone":          _extract_phone(html),
        "email":          _extract_email(html),
        "website":        _extract_website(html),
        "services":       _extract_services(html),
        "regions":        _extract_regions(html),
        "accreditations": _extract_accreditations(html),
        "cert_valid":     _extract_cert_valid(html),
        "lca_number":     _extract_company_number(html),
        "staff_count":    _extract_staff_count(html),
        "lca_member":     True,
        "scrape_error":   False,
    }


# ── Full directory scrape ────────────────────────────────────────────────────

def scrape_lca_directory(
    use_cache: bool = True,
    max_age_hours: int = 168,   # 7 days
    delay_range: tuple = (0.5, 1.5),
    progress_callback=None,
) -> list[dict]:
    """
    Scrape the entire LCA member directory.

    Args:
        use_cache:  Use cached results if available and fresh
        max_age_hours:  Cache freshness threshold in hours
        delay_range:  (min, max) seconds to wait between profile fetches
        progress_callback:  Optional callable(current, total) for progress

    Returns:
        List of company profile dicts
    """
    # Check cache
    if use_cache and os.path.exists(CACHE_FILE):
        try:
            mtime = os.path.getmtime(CACHE_FILE)
            age_hrs = (time.time() - mtime) / 3600
            if age_hrs < max_age_hours:
                with open(CACHE_FILE) as f:
                    cached = json.load(f)
                if cached:
                    log.info(f"LCA: using cached directory ({len(cached)} members, {age_hrs:.0f}h old)")
                    return cached
        except (json.JSONDecodeError, OSError):
            pass

    # Get member list
    members = get_member_list()
    if not members:
        log.error("LCA: failed to get member list from directory page")
        return []

    log.info(f"LCA: scraping {len(members)} member profiles...")
    results = []
    errors = 0

    for i, member in enumerate(members):
        if progress_callback:
            progress_callback(i + 1, len(members))

        profile = scrape_company_profile(member["name"], member["profile_url"])
        results.append(profile)

        if profile.get("scrape_error"):
            errors += 1

        if i < len(members) - 1:
            time.sleep(random.uniform(*delay_range))

        # Log progress every 50 companies
        if (i + 1) % 50 == 0:
            log.info(f"LCA: scraped {i+1}/{len(members)} profiles ({errors} errors)")

    log.info(f"LCA: completed — {len(results)} profiles, {errors} errors")

    # Save cache
    os.makedirs(os.path.dirname(CACHE_FILE), exist_ok=True)
    try:
        with open(CACHE_FILE, "w") as f:
            json.dump(results, f, indent=2)
        log.info(f"LCA: cached to {CACHE_FILE}")
    except OSError as e:
        log.warning(f"LCA: failed to cache: {e}")

    return results


# ── Pipeline integration: match LCA members to Companies House data ──────────

def _normalise_name(name: str) -> str:
    """Normalise company name for matching."""
    n = name.upper()
    # Remove common suffixes
    n = re.sub(r'\b(LIMITED|LTD|LLP|PLC|CIC|UK|T/A|TRADING\s+AS)\b', '', n)
    # Remove punctuation
    n = re.sub(r'[^A-Z0-9\s]', '', n)
    # Collapse whitespace
    n = re.sub(r'\s+', ' ', n).strip()
    return n


def match_lca_to_pipeline(lca_members: list[dict], pipeline_companies: list[dict]) -> dict:
    """
    Match LCA member names against pipeline company names.

    Returns dict keyed by company_number with LCA profile data for matched companies.
    """
    # Build normalised lookup from LCA data
    lca_lookup = {}
    for m in lca_members:
        norm = _normalise_name(m["name"])
        lca_lookup[norm] = m
        # Also index by first 2-3 significant words for fuzzy matching
        words = norm.split()
        if len(words) >= 2:
            lca_lookup[" ".join(words[:2])] = m
        if len(words) >= 3:
            lca_lookup[" ".join(words[:3])] = m

    matched = {}
    for company in pipeline_companies:
        co_name = company.get("company_name", "")
        co_num = company.get("company_number", "")
        if not co_name or not co_num:
            continue

        norm = _normalise_name(co_name)

        # Exact match on normalised name
        if norm in lca_lookup:
            matched[co_num] = lca_lookup[norm]
            continue

        # Partial match: check if pipeline name contains LCA name or vice versa
        for lca_norm, lca_data in lca_lookup.items():
            if len(lca_norm) < 6:
                continue  # too short for partial matching
            if lca_norm in norm or norm in lca_norm:
                matched[co_num] = lca_data
                break

    log.info(f"LCA: matched {len(matched)}/{len(pipeline_companies)} pipeline companies")
    return matched


def enrich_pipeline_with_lca(pipeline_companies: list[dict], lca_members: list[dict]) -> list[dict]:
    """
    Enrich pipeline companies with LCA membership data.

    Adds to each matched company:
      - lca_member: True
      - lca_services: list of services
      - lca_regions: list of regions
      - lca_accreditations: list of accreditations from LCA profile
      - lca_email: contact email from LCA
      - lca_phone: phone from LCA
      - lca_website: website from LCA (useful if pipeline didn't find one)
      - lca_cert_valid: certificate validity date
    """
    matches = match_lca_to_pipeline(lca_members, pipeline_companies)

    enriched_count = 0
    for company in pipeline_companies:
        co_num = company.get("company_number", "")
        if co_num in matches:
            lca = matches[co_num]
            company["lca_member"] = True
            company["lca_services"] = lca.get("services", [])
            company["lca_regions"] = lca.get("regions", [])
            company["lca_accreditations"] = lca.get("accreditations", [])
            company["lca_email"] = lca.get("email", "")
            company["lca_phone"] = lca.get("phone", "")
            company["lca_website"] = lca.get("website", "")
            company["lca_cert_valid"] = lca.get("cert_valid", "")
            company["lca_staff_count"] = lca.get("staff_count", "")

            # Backfill website if pipeline didn't find one
            contacts = company.get("contacts", {})
            if not contacts.get("website") and lca.get("website"):
                if "contacts" not in company:
                    company["contacts"] = {}
                company["contacts"]["website"] = lca["website"]
                company["contacts"]["website_source"] = "LCA directory"

            enriched_count += 1
        else:
            company.setdefault("lca_member", False)

    log.info(f"LCA: enriched {enriched_count} companies with LCA data")
    return pipeline_companies


# ── Standalone: generate LCA-sourced company list for pipeline input ─────────

def lca_as_pipeline_input() -> list[dict]:
    """
    Use LCA directory as a standalone lead source.

    Returns a list of dicts formatted for pipeline ingestion, with company
    names ready to be cross-referenced against Companies House.

    This is useful for building a targeted water treatment / legionella
    sector pipeline from a curated, verified source.
    """
    members = scrape_lca_directory()
    leads = []
    for m in members:
        if m.get("scrape_error"):
            continue
        leads.append({
            "source": "LCA",
            "source_name": m["name"],
            "source_url": m.get("profile_url", ""),
            "source_email": m.get("email", ""),
            "source_phone": m.get("phone", ""),
            "source_website": m.get("website", ""),
            "source_address": m.get("address", ""),
            "source_services": m.get("services", []),
            "source_regions": m.get("regions", []),
            "source_accreditations": m.get("accreditations", []),
            "lca_member": True,
        })
    return leads


# ── CLI entry point ──────────────────────────────────────────────────────────

if __name__ == "__main__":
    import sys
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")

    if "--list-only" in sys.argv:
        members = get_member_list()
        print(f"\nLCA Directory: {len(members)} members\n")
        for m in members:
            print(f"  {m['name']}")
        sys.exit(0)

    if "--test" in sys.argv:
        # Scrape just a few profiles to verify extraction works
        members = get_member_list()
        test_sample = members[:5]
        print(f"\nTesting with {len(test_sample)} profiles...\n")
        for m in test_sample:
            profile = scrape_company_profile(m["name"], m["profile_url"])
            print(f"\n{'='*60}")
            print(f"Name:      {profile['name']}")
            print(f"Address:   {profile.get('address', '-')}")
            print(f"Phone:     {profile.get('phone', '-')}")
            print(f"Email:     {profile.get('email', '-')}")
            print(f"Website:   {profile.get('website', '-')}")
            print(f"Services:  {', '.join(profile.get('services', []))}")
            print(f"Regions:   {', '.join(profile.get('regions', []))}")
            print(f"Accreds:   {', '.join(profile.get('accreditations', []))}")
            print(f"Cert:      {profile.get('cert_valid', '-')}")
            print(f"Staff:     {profile.get('staff_count', '-')}")
            time.sleep(1)
        sys.exit(0)

    # Full scrape
    def _progress(cur, total):
        print(f"\r  [{cur}/{total}] ...", end="", flush=True)

    results = scrape_lca_directory(progress_callback=_progress)
    print(f"\n\nScraped {len(results)} LCA members")

    # Summary stats
    with_email = sum(1 for r in results if r.get("email"))
    with_phone = sum(1 for r in results if r.get("phone"))
    with_site  = sum(1 for r in results if r.get("website"))
    with_addr  = sum(1 for r in results if r.get("address"))
    errors     = sum(1 for r in results if r.get("scrape_error"))

    print(f"  With email:   {with_email}")
    print(f"  With phone:   {with_phone}")
    print(f"  With website: {with_site}")
    print(f"  With address: {with_addr}")
    print(f"  Errors:       {errors}")
