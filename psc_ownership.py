"""
psc_ownership.py — PSC Chain Tracer & PE Ownership Detection

Traces the ownership chain through Companies House PSC register to identify
ultimate beneficial owners and flag PE-backed companies.

For each company:
  1. Fetch PSC data from CH API
  2. If corporate PSC found, recursively trace up the chain (max 5 levels)
  3. Score each node for PE signals (name patterns, jurisdiction, entity type)
  4. Output: ultimate owner, chain, PE likelihood, founder-led flag

PE detection signals:
  - Name patterns: "TopCo", "MidCo", "BidCo", "Capital", "Partners", "Fund", etc.
  - Jurisdictions: Jersey, Guernsey, Cayman, Luxembourg (PE fund favourites)
  - Entity types: LP/LLP structures (standard PE fund vehicle)
  - Known PE firms: ~100+ active UK mid-market PE firms
  - Chain depth: 3+ levels of holding companies is a PE hallmark

Output per company:
  - psc_type: "individual" | "corporate" | "mixed"
  - immediate_owner: name of direct PSC
  - ultimate_owner: name at top of chain
  - ownership_chain: list of entity names from target to ultimate
  - chain_depth: number of levels traced
  - pe_backed: True/False
  - pe_confidence: "High" | "Medium" | "Low" | "None"
  - pe_firm_name: identified PE firm (if any)
  - pe_signals: list of signals that triggered detection
  - jurisdiction_flags: foreign jurisdictions in chain
  - founder_led: True if ultimate owner is individual (likely founder)
  - data_tier: "Tier 1 — Companies House PSC register"
"""

import re
import os
import json
import time
import requests
from concurrent.futures import ThreadPoolExecutor, as_completed

import config as cfg

# ── Companies House API ──────────────────────────────────────────────────────

BASE = "https://api.company-information.service.gov.uk"

_api_keys = []
_key_idx = 0


def _load_keys():
    global _api_keys
    if _api_keys:
        return
    env_path = os.path.join(os.path.dirname(__file__), ".env")
    if os.path.exists(env_path):
        with open(env_path) as f:
            for line in f:
                if line.startswith("CH_API_KEY") and "=" in line:
                    _, v = line.strip().split("=", 1)
                    if v:
                        _api_keys.append(v)
    if not _api_keys:
        key = os.environ.get("CH_API_KEY", "")
        if key:
            _api_keys.append(key)


def _get_key():
    global _key_idx
    _load_keys()
    if not _api_keys:
        return ""
    key = _api_keys[_key_idx % len(_api_keys)]
    _key_idx += 1
    return key


def _ch_get(path, retries=3):
    """GET a Companies House API endpoint with key rotation."""
    url = BASE + path if path.startswith("/") else path
    for attempt in range(retries):
        try:
            key = _get_key()
            r = requests.get(url, auth=(key, ""), timeout=15)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return {}
            if r.status_code == 429:
                wait = min(10 * (2 ** attempt), 60)
                time.sleep(wait)
                continue
            if r.status_code in (401, 403):
                time.sleep(1)
                continue
        except Exception:
            time.sleep(2)
    return {}


# ── Known PE Firms ───────────────────────────────────────────────────────────

KNOWN_PE_FIRMS = {
    # UK mid-market
    "3i", "ldc", "lloyds development capital", "bgf", "inflexion",
    "northedge", "palatine", "livingbridge", "august equity",
    "elysian capital", "synova", "waterfall", "graphite capital",
    "hg capital", "cinven", "permira", "apax", "bridgepoint",
    "kkr", "carlyle", "advent", "bain capital", "eqt",
    "montagu", "charterhouse", "terra firma", "cvc",
    "bowmark", "lyceum capital", "endless", "rcapital",
    "rutland partners", "sovereign capital", "lonsdale capital",
    "marlowe", "ares management", "h.i.g", "hig capital",
    "antin infrastructure", "macquarie", "dalmore capital",
    "equistone", "triton", "silver lake", "thoma bravo",
    "warburg pincus", "general atlantic", "vista equity",
    "phoenix equity", "ethos", "archimed", "ardian",
    "pai partners", "intermediate capital", "icg",
    "duke street", "aurelius", "alcentra", "bluegem",
    "oakley capital", "pollen street", "vitruvian",
    # Environmental/infrastructure specific
    "ancala partners", "infracapital", "foresight group",
    "sdcl", "gresham house", "impax", "green investment group",
    # Water/utilities specific
    "pennon", "severn trent", "anglian water", "united utilities",
    "kelda group", "wessex water", "dwr cymru",
}

# ── PE Name Patterns ─────────────────────────────────────────────────────────

PE_NAME_PATTERNS = [
    r"\b(topco|midco|bidco|holdco|newco|finco|parentco)\b",
    r"\b(capital|partners|equity|ventures|fund|invest)",
    r"\b(acquisition|management|advisory|asset)\b.*\b(ltd|limited|llp|lp)\b",
    r"\blp\b$",                      # ends with LP
    r"\bllp\b$",                     # ends with LLP
    r"\bnominee",                     # nominee companies
    r"\btrustee",                     # trust structures
]

# ── PE Jurisdiction Flags ────────────────────────────────────────────────────

PE_JURISDICTIONS = {
    "jersey", "guernsey", "cayman", "cayman islands",
    "luxembourg", "bermuda", "british virgin islands", "bvi",
    "isle of man", "mauritius", "delaware", "ireland",
    "netherlands", "scotland",  # Scotland sometimes used for LP structures
}


# ── Core Logic ───────────────────────────────────────────────────────────────

def _score_pe_signals(name, kind="", place="", natures=None):
    """Score a single PSC node for PE signals. Returns (score, signals)."""
    signals = []
    score = 0
    name_lower = name.lower()
    place_lower = (place or "").lower()

    # 1. Known PE firm match
    for firm in KNOWN_PE_FIRMS:
        if firm in name_lower:
            signals.append(f"Known PE firm: {firm}")
            score += 50
            break

    # 2. PE name patterns
    for pattern in PE_NAME_PATTERNS:
        if re.search(pattern, name_lower):
            signals.append(f"PE name pattern: {pattern}")
            score += 20
            break

    # 3. Jurisdiction
    for j in PE_JURISDICTIONS:
        if j in place_lower or j in name_lower:
            signals.append(f"PE jurisdiction: {j}")
            score += 25
            break

    # 4. Corporate entity (vs individual)
    if "corporate" in (kind or "").lower():
        signals.append("Corporate PSC (not individual)")
        score += 5

    # 5. Control patterns (75-100% is typical PE full buyout)
    if natures:
        control_str = " ".join(natures).lower()
        if "75-to-100" in control_str:
            signals.append("75-100% control (full buyout pattern)")
            score += 10

    return score, signals


def trace_ownership_chain(company_number, max_depth=5):
    """
    Recursively trace PSC chain to find ultimate owner.
    Returns dict with chain details and PE detection results.
    """
    chain = []
    all_signals = []
    total_pe_score = 0
    jurisdictions = []
    visited = set()
    pe_firm_name = ""
    ultimate_owner = ""
    ultimate_kind = ""

    def _trace(comp_num, depth):
        nonlocal total_pe_score, pe_firm_name, ultimate_owner, ultimate_kind

        if comp_num in visited or depth > max_depth:
            return
        visited.add(comp_num)

        psc_data = _ch_get(f"/company/{comp_num}/persons-with-significant-control?items_per_page=25")
        items = psc_data.get("items", [])

        for p in items:
            kind = p.get("kind", "")
            name = p.get("name", "")
            ident = p.get("identification", {})
            reg_num = ident.get("registration_number", "")
            place = ident.get("place_registered", "")
            natures = p.get("natures_of_control", [])

            # Score this node
            pe_score, signals = _score_pe_signals(name, kind, place, natures)
            total_pe_score += pe_score
            all_signals.extend(signals)

            if place and place.lower() not in ("companies house", "england", "england and wales",
                                                "wales", "uk", "united kingdom", "companies house england and wales",
                                                "companies house, england and wales"):
                jurisdictions.append(place)

            # Check for known PE firm
            if not pe_firm_name:
                for firm in KNOWN_PE_FIRMS:
                    if firm in name.lower():
                        pe_firm_name = name
                        break

            chain.append({
                "depth": depth,
                "name": name,
                "kind": "corporate" if "corporate" in kind else "individual",
                "reg_number": reg_num,
                "place_registered": place,
                "natures": natures,
                "pe_score": pe_score,
                "pe_signals": signals,
            })

            # Track ultimate owner (deepest node)
            if depth >= len(chain) - 1:
                ultimate_owner = name
                ultimate_kind = kind

            # Recurse into corporate PSCs
            if "corporate" in kind and reg_num and reg_num not in visited:
                _trace(reg_num, depth + 1)

    _trace(company_number, 0)

    # If no chain found at all, the company's own PSCs weren't fetched (API issue)
    if not chain:
        return None

    # Determine PE confidence from total score
    if total_pe_score >= 60:
        pe_confidence = "High"
    elif total_pe_score >= 30:
        pe_confidence = "Medium"
    elif total_pe_score >= 10:
        pe_confidence = "Low"
    else:
        pe_confidence = "None"

    # Check if founder-led (ultimate owner is individual, chain depth <= 1)
    max_depth_seen = max(n["depth"] for n in chain) if chain else 0
    has_individual_ultimate = any(
        n["kind"] == "individual" and n["depth"] == max_depth_seen
        for n in chain
    )
    has_corporate_only = all(n["kind"] == "corporate" for n in chain)
    founder_led = has_individual_ultimate and max_depth_seen <= 1 and total_pe_score < 20

    # Build readable chain string
    chain_names = []
    seen_names = set()
    for n in sorted(chain, key=lambda x: x["depth"]):
        if n["name"] not in seen_names:
            chain_names.append(n["name"])
            seen_names.add(n["name"])

    # PSC type
    kinds = set(n["kind"] for n in chain if n["depth"] == 0)
    if kinds == {"corporate"}:
        psc_type = "corporate"
    elif kinds == {"individual"}:
        psc_type = "individual"
    else:
        psc_type = "mixed"

    # Immediate owner (depth 0)
    immediate = next((n["name"] for n in chain if n["depth"] == 0), "")

    return {
        "psc_type": psc_type,
        "immediate_owner": immediate,
        "ultimate_owner": ultimate_owner,
        "ownership_chain": chain_names,
        "chain_depth": max_depth_seen,
        "pe_backed": pe_confidence in ("High", "Medium"),
        "pe_confidence": pe_confidence,
        "pe_firm_name": pe_firm_name,
        "pe_signals": list(set(all_signals)),
        "pe_score": total_pe_score,
        "jurisdiction_flags": list(set(jurisdictions)),
        "founder_led": founder_led,
        "owner_psc_chain": chain,
        "data_tier": "Tier 1 — Companies House PSC register",
    }


def enrich_psc_ownership(company):
    """
    Full PSC ownership enrichment for one company.
    Traces chain and returns ownership analysis dict.
    """
    number = company.get("company_number", "")
    if not number:
        return {"pe_confidence": "None", "pe_backed": False, "data_tier": "N/A — no company number"}

    result = trace_ownership_chain(number)
    if result is None:
        return {"pe_confidence": "None", "pe_backed": False, "data_tier": "N/A — no PSC data"}

    return result


def run():
    """Run PSC ownership enrichment for all pipeline companies."""
    enriched_path = os.path.join(cfg.OUTPUT_DIR, cfg.ENRICHED_JSON)
    with open(enriched_path) as f:
        companies = json.load(f)

    print(f"\nPSC Ownership Tracer — {len(companies)} companies")
    print(f"  API keys loaded: {len(_api_keys) if _api_keys else 'loading...'}")
    _load_keys()
    print(f"  API keys available: {len(_api_keys)}")

    done = 0
    pe_count = 0
    founder_count = 0
    corp_count = 0
    batch_size = 30

    for batch_start in range(0, len(companies), batch_size):
        batch = list(enumerate(companies[batch_start:batch_start + batch_size],
                               start=batch_start))

        def _enrich(args):
            idx, c = args
            result = enrich_psc_ownership(c)
            return idx, result

        with ThreadPoolExecutor(max_workers=4) as exe:
            futs = [exe.submit(_enrich, (idx, c)) for idx, c in batch]
            for fut in as_completed(futs):
                idx, result = fut.result()
                companies[idx]["ownership"] = result
                companies[idx]["pe_backed"] = result.get("pe_backed", False)
                companies[idx]["pe_confidence"] = result.get("pe_confidence", "None")
                done += 1

                if result.get("pe_backed"):
                    pe_count += 1
                if result.get("founder_led"):
                    founder_count += 1
                if result.get("psc_type") == "corporate":
                    corp_count += 1

        # Save checkpoint
        with open(enriched_path, "w") as f:
            json.dump(companies, f, indent=2)
        print(f"  {done}/{len(companies)} | PE: {pe_count} | Founder-led: {founder_count} | Corporate: {corp_count}")
        import sys
        sys.stdout.flush()

    print(f"\n{'='*60}")
    print(f"PSC Ownership Enrichment Complete")
    print(f"  Total companies:  {len(companies)}")
    print(f"  PE-backed:        {pe_count} ({pe_count*100//len(companies)}%)")
    print(f"  Founder-led:      {founder_count} ({founder_count*100//len(companies)}%)")
    print(f"  Corporate PSC:    {corp_count} ({corp_count*100//len(companies)}%)")
    print(f"{'='*60}")

    return companies


if __name__ == "__main__":
    run()
