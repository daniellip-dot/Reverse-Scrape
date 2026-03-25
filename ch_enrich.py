"""
ch_enrich.py — Companies House API enrichment (Step 3)

For each filtered company:
  1. GET /company/{number}          -> date_of_creation, SIC codes, company type,
                                       registered address, accounts info
  2. GET /company/{number}/officers -> active directors (name, DOB, appointment date,
                                       occupation, nationality, role)
  3. GET /company/{number}/charges  -> outstanding_charges count
  4. GET /company/{number}/persons-with-significant-control -> PSC / corporate owner
  5. Compute derived fields:
       - company_age_years  (current year - incorporation year)
       - director_count     (active officers only)
       - is_family          (shared surname heuristic)
       - corporate_owner    (any PSC is a corporate entity)
       - owner_name         (PSC name)
       - pe_likelihood      (heuristic: VC/PE in PSC name, corporate PSC structure)
       - dealability        (score from director age / tenure / board size)
       - succession_signals (preliminary: director age, tenure)
"""

import json
import os
import time
import datetime
from collections import Counter

import config

BASE = "https://api.company-information.service.gov.uk"


def _ch_get(path: str, retries: int = 3) -> dict:
    """GET a Companies House API endpoint; returns {} on failure."""
    import requests
    from api_keys import get_auth
    url = BASE + path if path.startswith("/") else path
    attempt = 0
    while attempt < retries:
        try:
            r = requests.get(url, auth=get_auth(), timeout=20)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return {}
            if r.status_code in (401, 403):
                print(f"  AUTH ERROR {r.status_code} on {path[:50]} — key may be invalid", flush=True)
                attempt += 1
                time.sleep(2)
                continue
            if r.status_code == 429:
                wait = min(30 * (2 ** attempt), 180)
                print(f"  429 on {path[:50]}... waiting {wait}s", flush=True)
                time.sleep(wait)
                attempt += 1
                continue
            attempt += 1
        except Exception as exc:
            print(f"  CH API error on {path[:50]}: {exc}", flush=True)
            attempt += 1
            time.sleep(1)
    return {}


def _parse_officers(officers_data: dict) -> list:
    """Extract active directors from the /officers response."""
    items = officers_data.get("items", []) if isinstance(officers_data, dict) else []
    active = []
    skip_roles = {"secretary", "corporate-secretary", "corporate-nominee-secretary",
                  "nominee-secretary", "judicial-factor", "cif-agent"}
    for o in items:
        if o.get("resigned_on"):
            continue
        role = (o.get("officer_role") or "").lower()
        if role in skip_roles:
            continue
        dob_raw = o.get("date_of_birth") or {}
        name = o.get("name", "")
        if "," in name:
            parts = name.split(",", 1)
            name = f"{parts[1].strip().title()} {parts[0].strip().title()}"
        active.append({
            "name":          name,
            "role":          o.get("officer_role", "director"),
            "occupation":    o.get("occupation", ""),
            "nationality":   o.get("nationality", ""),
            "appointed_on":  o.get("appointed_on", ""),
            "resigned_on":   None,
            "date_of_birth": {
                "month": dob_raw.get("month"),
                "year":  dob_raw.get("year"),
            },
        })
    return active


def _compute_director_age(dob: dict, ref_year: int = None) -> int:
    """Return director age from DOB dict {month, year} or None."""
    year = (dob or {}).get("year")
    if not year:
        return None
    ref_year = ref_year or datetime.date.today().year
    return ref_year - int(year)


def _is_family_business(directors: list) -> bool:
    """True if two or more active directors share the same surname."""
    if len(directors) < 2:
        return False
    surnames = []
    for d in directors:
        parts = (d.get("name") or "").strip().split()
        if parts:
            surnames.append(parts[-1].lower())
    counts = Counter(surnames)
    return any(v >= 2 for v in counts.values())


def _parse_psc(psc_data: dict) -> dict:
    """Extract corporate owner info + individual PSC details from the CH PSC response."""
    items = (psc_data or {}).get("items", []) if isinstance(psc_data, dict) else []
    corp_owners = []
    individual_owners = []
    psc_list = []  # Full PSC records for the Excel PSC sheet

    for p in items:
        kind = (p.get("kind") or "").lower()
        name = p.get("name", "")
        nationality = p.get("nationality", "")
        natures = p.get("natures_of_control", [])
        control_nature = ", ".join(natures) if natures else ""

        if "corporate" in kind or "legal" in kind:
            corp_owners.append(name)
            psc_list.append({
                "name": name,
                "type": "Corporate",
                "nationality": p.get("country_of_residence", ""),
                "control_nature": control_nature,
                "reg_number": p.get("identification", {}).get("registration_number", ""),
            })
        else:
            individual_owners.append(name)
            psc_list.append({
                "name": name,
                "type": "Individual",
                "nationality": nationality,
                "control_nature": control_nature,
                "reg_number": "",
            })

    result = {"psc_list": psc_list}

    if corp_owners:
        pe_kws = ["capital", "investments", "partners", "equity", "ventures",
                  "holdings", "fund", "asset", "management", "growth"]
        corp_lower = " ".join(corp_owners).lower()
        pe_signal = any(kw in corp_lower for kw in pe_kws)
        result.update({
            "corporate_owner": True,
            "owner_name":      corp_owners[0],
            "pe_likelihood":   "High" if pe_signal else "Medium",
        })
    elif individual_owners:
        result.update({
            "corporate_owner": False,
            "owner_name":      individual_owners[0],
            "pe_likelihood":   "Low",
        })
    else:
        result.update({"corporate_owner": False, "owner_name": "", "pe_likelihood": "Low"})

    return result


def _compute_succession(directors: list) -> dict:
    """Lightweight succession signal (refined by sell_signals.py later)."""
    this_year = datetime.date.today().year
    ages = [_compute_director_age(d.get("date_of_birth", {}), this_year) for d in directors]
    ages = [a for a in ages if a is not None]
    max_age = max(ages) if ages else None
    avg_age = round(sum(ages) / len(ages), 1) if ages else None
    total = 0
    if max_age:
        if max_age >= 65:
            total = 9
        elif max_age >= 60:
            total = 7
        elif max_age >= 55:
            total = 4
        elif max_age >= 50:
            total = 2
    return {"total": total, "max_age": max_age, "avg_age": avg_age}


def _compute_dealability(directors: list, inc_year: int) -> dict:
    """Quick dealability score proxy (refined by acquisition_score.py later)."""
    this_year = datetime.date.today().year
    score = 0
    signals = []
    n = len(directors)

    if n == 0:
        return {"score": 0, "signals": ["No director data available"]}

    if n <= 2:
        score += 3; signals.append("Small board (<=2 directors) — simpler deal structure")
    elif n <= 4:
        score += 2; signals.append("Compact board (3-4 directors)")
    else:
        score += 1

    ages = [_compute_director_age(d.get("date_of_birth", {}), this_year) for d in directors]
    ages = [a for a in ages if a is not None]
    if ages:
        max_age = max(ages)
        if max_age >= 60:
            score += 4; signals.append(f"Oldest director {max_age} — succession pressure")
        elif max_age >= 55:
            score += 2; signals.append(f"Oldest director {max_age} — approaching retirement")

    if inc_year:
        company_age = this_year - inc_year
        if company_age >= 20:
            score += 3; signals.append(f"Company {company_age} yrs — long-standing, exit-ready")
        elif company_age >= 10:
            score += 1

    return {"score": min(10, score), "signals": signals}


def enrich_company(company: dict) -> dict:
    """Enrich a single company dict in-place with data from the CH API."""
    number = (company.get("company_number") or "").strip()
    if not number:
        return company

    # 1. Company profile
    profile = _ch_get(f"/company/{number}")
    if profile:
        company["date_of_creation"] = profile.get("date_of_creation", "")
        company["company_status"]   = profile.get("company_status", company.get("company_status", ""))
        company["company_type"]     = profile.get("type", company.get("company_type", ""))
        profile_sics = [str(s).strip() for s in (profile.get("sic_codes") or [])]
        if profile_sics:
            company["sic_codes"] = profile_sics
        ra = profile.get("registered_office_address") or {}
        if ra:
            company["registered_office_address"] = ra
        accts = profile.get("accounts") or {}
        last_accts = accts.get("last_accounts") or {}
        company["accounts_type"]      = last_accts.get("type", "")
        company["accounts_period_end"] = last_accts.get("period_end_on", "")
        conf_stmt = profile.get("confirmation_statement") or {}
        company["last_confirmation_stmt"] = conf_stmt.get("last_made_up_to", "")

    # 2. Company age
    doc = company.get("date_of_creation", "")
    inc_year = None
    if doc and len(doc) >= 4:
        try:
            inc_year = int(doc[:4])
            company["company_age_years"] = datetime.date.today().year - inc_year
        except ValueError:
            company["company_age_years"] = 0
    else:
        company["company_age_years"] = company.get("company_age_years", 0)

    # 3. Officers / directors (paginate if >100 officers)
    officers_data = _ch_get(f"/company/{number}/officers?items_per_page=100")
    # Paginate if company has many officers (large companies)
    all_officer_items = (officers_data.get("items") or []) if isinstance(officers_data, dict) else []
    total_results = officers_data.get("total_results", len(all_officer_items)) if isinstance(officers_data, dict) else 0
    if total_results > 100 and len(all_officer_items) < total_results:
        page2 = _ch_get(f"/company/{number}/officers?items_per_page=100&start_index=100")
        if isinstance(page2, dict) and page2.get("items"):
            all_officer_items.extend(page2["items"])
    officers_data_full = {"items": all_officer_items, "total_results": total_results}
    directors = _parse_officers(officers_data_full)
    company["directors"]      = directors
    company["director_count"] = len(directors)
    company["is_family"]      = _is_family_business(directors)

    ss = _compute_succession(directors)
    company["succession_signals"] = ss
    company["dealability"] = _compute_dealability(directors, inc_year)

    # 4. Charges
    charges_data = _ch_get(f"/company/{number}/charges?items_per_page=25")
    outstanding = 0
    if isinstance(charges_data, dict):
        for ch in (charges_data.get("items") or []):
            if (ch.get("status") or "").lower() in ("outstanding", "part-satisfied"):
                outstanding += 1
    company["outstanding_charges"] = outstanding if outstanding else None

    # 5. PSC / corporate ownership
    psc_data = _ch_get(f"/company/{number}/persons-with-significant-control?items_per_page=25")
    psc_info = _parse_psc(psc_data)
    company.update(psc_info)

    return company


# ── Legacy functions used by build_excel.py for offline grading ───────────────

def grade(score: int) -> str:
    """Return acquisition grade letter from a 0-100 score."""
    if score >= 80: return "A+"
    if score >= 70: return "A"
    if score >= 60: return "B+"
    if score >= 50: return "B"
    if score >= 40: return "C"
    if score >= 30: return "D"
    return "F"


def succession_score(directors: list) -> dict:
    """Compute succession score from a directors list (called by build_excel normaliser)."""
    return _compute_succession(directors)


def acquisition_score(age_years, succession, pe_likelihood, dealability, charges=None):
    """Lightweight offline acquisition score (called by build_excel normaliser)."""
    score = 0
    # Age factor (0-15)
    if age_years >= 20: score += 15
    elif age_years >= 10: score += 10
    elif age_years >= 5: score += 5
    # Succession factor (0-20)
    ss = succession if isinstance(succession, dict) else {}
    score += min(20, (ss.get("total", 0) or 0) * 2)
    # PE factor (0-15)
    if pe_likelihood == "Low": score += 15  # No PE = more likely available
    elif pe_likelihood == "Medium": score += 5
    # Dealability factor (0-20)
    dl = dealability if isinstance(dealability, dict) else {}
    score += min(20, (dl.get("score", 0) or 0) * 2)
    # Charges factor (0-5)
    if charges and isinstance(charges, dict):
        if charges.get("outstanding_charges", 0) == 0: score += 5
    return {"total": min(100, score)}


def run():
    """Run CH API enrichment on filtered_companies.json -> enriched_companies.json."""
    from api_keys import init as _init_keys
    _init_keys()

    filtered_path = os.path.join(config.OUTPUT_DIR, config.FILTERED_JSON)
    enriched_path = os.path.join(config.OUTPUT_DIR, config.ENRICHED_JSON)

    if not os.path.exists(filtered_path):
        print(f"  Filtered data not found: {filtered_path}")
        return

    with open(filtered_path) as f:
        companies = json.load(f)

    print(f"  Enriching {len(companies)} companies via Companies House API...")

    enriched = []
    for i, company in enumerate(companies, 1):
        name   = company.get("company_name", "")
        number = company.get("company_number", "")
        print(f"  [{i}/{len(companies)}] {name} ({number})", end="", flush=True)
        try:
            enriched_co = enrich_company(company)
            dirs = enriched_co.get("director_count", 0)
            age  = enriched_co.get("company_age_years", 0)
            sics = ", ".join(enriched_co.get("sic_codes", [])[:2])
            print(f" -> {dirs} directors | age {age}yr | SIC: {sics or 'none'}", flush=True)
            enriched.append(enriched_co)
        except Exception as exc:
            import traceback
            print(f" WARNING: enrichment failed: {exc}", flush=True)
            traceback.print_exc()
            enriched.append(company)

        time.sleep(0.25)

    with open(enriched_path, "w") as f:
        json.dump(enriched, f, indent=2)

    dirs_found = sum(1 for c in enriched if c.get("director_count", 0) > 0)
    print(f"\n  Enrichment complete: {len(enriched)} companies ({dirs_found} with director data)")
    print(f"  Saved -> {enriched_path}")
