"""
contracts_finder.py — Government Contracts Intelligence

Searches UK government procurement databases for contracts awarded to
target companies. Revenue visibility from government contracts is a
key PE due diligence signal (recurring, creditworthy counterparty).

APIs used (both free, no auth required):
  1. Contracts Finder OCDS API — contracts on Contracts Finder
     https://www.contractsfinder.service.gov.uk/Published/Notices/OCDS/Search
  2. Find a Tender (FTS) OCDS API — contracts >= threshold (post-Brexit)
     https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages

Output per company:
  - contracts_found         — number of contracts found
  - total_contract_value    — cumulative GBP value
  - latest_contract_date    — most recent award date
  - buyers                  — list of awarding authorities
  - contract_list           — up to 10 contracts with detail
  - revenue_quality         — signal: "Government-backed recurring revenue"
  - data_tier               — Tier 1 (public register)
"""

import requests
import json
import time
import os
import re
from datetime import datetime

import config as cfg


# ── Working API endpoints (as of Mar 2026) ──
CF_OCDS_SEARCH = "https://www.contractsfinder.service.gov.uk/Published/Notices/OCDS/Search"
FTS_OCDS_SEARCH = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"

HEADERS = {
    "Accept":       "application/json",
    "User-Agent":   "PE-Pipeline/1.0 (+research)",
}

SESSION = requests.Session()
SESSION.headers.update(HEADERS)


def _clean_company_name(name):
    """Strip legal suffixes for better matching."""
    return re.sub(r"\b(LIMITED|LTD|PLC|LLP|LP|INC)\b\.?", "", name.upper()).strip()


def _name_match(query: str, target: str) -> bool:
    """Fuzzy supplier name match — check significant words overlap."""
    query_words = set(w.lower() for w in _clean_company_name(query).split() if len(w) > 2)
    if not query_words:
        return False
    target_lower = target.lower()
    matches = sum(1 for w in query_words if w in target_lower)
    return matches / len(query_words) >= 0.5


def _cf_search(company_name: str, max_results: int = 10) -> list[dict]:
    """
    Search Contracts Finder via OCDS API by keyword (supplier name).
    Returns normalised list of contract dicts where the supplier matches.
    """
    clean_name = _clean_company_name(company_name)

    try:
        r = SESSION.get(
            CF_OCDS_SEARCH,
            params={"keyword": clean_name, "stages": "award", "limit": max_results},
            timeout=15,
        )
        if r.status_code != 200:
            return []
        data = r.json()
        releases = data.get("releases", [])
    except Exception:
        return []

    contracts = []
    for rel in releases:
        awards = rel.get("awards", [])
        for award in awards:
            suppliers = award.get("suppliers", [])
            sup_names = " ".join((s.get("name") or "") for s in suppliers)

            if not _name_match(company_name, sup_names):
                continue

            try:
                value = float(award.get("value", {}).get("amount", 0) or 0)
            except (TypeError, ValueError):
                value = 0

            tender = rel.get("tender", {})
            parties = rel.get("parties", [])
            buyer_name = next(
                (p.get("name", "") for p in parties if "buyer" in p.get("roles", [])),
                "",
            )

            contracts.append({
                "source":       "Contracts Finder",
                "title":        tender.get("title", ""),
                "buyer":        buyer_name,
                "awarded_date": award.get("date", ""),
                "value_gbp":    value,
                "description":  (tender.get("description", "") or "")[:200],
                "data_tier":    "Tier 1 — Contracts Finder (public register)",
            })

    return contracts


def _fts_search(company_name: str, max_results: int = 10) -> list[dict]:
    """
    Search Find a Tender OCDS API.
    Note: FTS API does NOT support keyword search — only date-range filtering.
    We fetch recent awards and filter by supplier name locally.
    For efficiency, we only do this for a small window.
    """
    # FTS doesn't support keyword search, so we skip it to avoid
    # pulling thousands of unrelated records. The CF OCDS API covers
    # most UK public sector contracts.
    return []


def enrich_contracts(company: dict) -> dict:
    """
    Full contract enrichment for one company.
    Searches Contracts Finder OCDS API.
    """
    name = company.get("company_name", "")

    cf_results = _cf_search(name)
    time.sleep(0.3)

    all_contracts = cf_results

    # Deduplicate by title + buyer similarity
    seen = set()
    unique = []
    for c in all_contracts:
        key = (c["title"][:30].lower(), c["buyer"][:20].lower())
        if key not in seen:
            seen.add(key)
            unique.append(c)

    # Aggregate stats
    total_value = sum(c["value_gbp"] for c in unique if c["value_gbp"])
    buyers = list({c["buyer"] for c in unique if c["buyer"]})
    dates = [c["awarded_date"] for c in unique if c.get("awarded_date")]
    latest_date = max(dates) if dates else ""

    # Revenue quality signal
    if len(unique) >= 3:
        revenue_quality = "Strong — multiple government contracts (recurring revenue signal)"
    elif len(unique) >= 1:
        revenue_quality = "Present — government contract(s) identified"
    else:
        revenue_quality = "None detected"

    return {
        "contracts_found":      len(unique),
        "total_contract_value": round(total_value),
        "latest_contract_date": latest_date,
        "buyers":               buyers[:10],
        "buyer_count":          len(buyers),
        "contract_list":        unique[:10],
        "revenue_quality":      revenue_quality,
        "data_tier":            "Tier 1 — Contracts Finder OCDS (public register)",
    }


def run():
    enriched_path = os.path.join(cfg.OUTPUT_DIR, cfg.ENRICHED_JSON)
    with open(enriched_path) as f:
        companies = json.load(f)

    top_n = getattr(cfg, "CONTRACTS_TOP_N", None)
    to_enrich = companies[:top_n] if top_n else companies
    skipped = len(companies) - len(to_enrich)

    print(f"\nContracts Finder enrichment for {len(to_enrich)} companies"
          + (f" (top {top_n})" if top_n else " (all)")
          + (f" — {skipped} skipped" if skipped else "") + "...")

    def _enrich_one_contract(c):
        from concurrent_pipeline import rate_limited_sleep
        result = enrich_contracts(c)
        c["government_contracts"] = result
        rate_limited_sleep()
        return c

    with_contracts = 0
    if len(to_enrich) > 1:
        from concurrent_pipeline import process_batch
        to_enrich = process_batch(
            items=to_enrich,
            func=_enrich_one_contract,
            max_workers=min(8, len(to_enrich)),
            description="Gov. contracts (Contracts Finder OCDS)",
        )
        to_enrich = [c for c in to_enrich if c is not None]
        if top_n:
            companies[:top_n] = to_enrich
        else:
            companies[:] = to_enrich
    else:
        for i, c in enumerate(to_enrich):
            if i % 10 == 0:
                print(f"  [{i+1}/{len(to_enrich)}] processing...")
            _enrich_one_contract(c)

    for c in to_enrich:
        if c.get("government_contracts", {}).get("contracts_found", 0) > 0:
            with_contracts += 1

    for c in companies[top_n:]:
        c["government_contracts"] = {
            "contracts_found": 0, "revenue_quality": "Not searched", "data_tier": "N/A"
        }

    out_path = os.path.join(cfg.OUTPUT_DIR, cfg.ENRICHED_JSON)
    with open(out_path, "w") as f:
        json.dump(companies, f, indent=2)

    print(f"\nContracts enrichment complete → {out_path}")
    print(f"  {with_contracts} / {len(to_enrich)} companies have government contracts")
    return companies


if __name__ == "__main__":
    run()
