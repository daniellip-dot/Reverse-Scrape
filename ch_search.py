"""Companies House API search via search/companies endpoint."""
import json
import os
from typing import List, Dict, Set, Any
import time
from api_keys import get_balanced_key, track_request_start, track_request_end
import config


def _search_companies(query: str, max_results: int = 500) -> List[Dict[str, Any]]:
    """
    Search Companies House API for companies matching a query.

    Args:
        query: Company name or search term
        max_results: Maximum number of results to return

    Returns:
        List of company dictionaries from Companies House API
    """
    try:
        import requests
    except ImportError:
        print("  ⚠ requests library not available — search cannot proceed")
        return []

    companies = []
    seen_numbers = set()
    page = 0
    items_per_page = 100

    # API endpoint for company search
    url = "https://api.company-information.service.gov.uk/search/companies"

    while len(companies) < max_results:
        api_key = get_balanced_key()
        if not api_key:
            print("  ❌ No API keys available")
            break

        params = {
            "q": query,
            "items_per_page": min(100, items_per_page),
            "start_index": page * items_per_page
        }

        try:
            # Track request start for load balancing
            track_request_start(api_key)

            response = requests.get(
                url,
                params=params,
                auth=(api_key, ""),
                timeout=10
            )

            if response.status_code == 429:
                # Rate limited - wait and retry
                track_request_end(api_key, success=False)
                wait_time = int(response.headers.get("Retry-After", 5))
                print(f"  ⏸️  Rate limited — waiting {wait_time} seconds...")
                time.sleep(wait_time)
                continue
            elif response.status_code != 200:
                # Track failure
                track_request_end(api_key, success=False)
                print(f"  ⚠ API error {response.status_code}: {response.text}")
                break

            # Track successful request
            track_request_end(api_key, success=True)

            data = response.json()
            items = data.get("items", [])

            if not items:
                break  # No more results

            for item in items:
                company_number = item.get("company_number")
                if company_number not in seen_numbers:
                    seen_numbers.add(company_number)
                    companies.append({
                        "company_number": company_number,
                        "company_name": item.get("title", ""),
                        "company_status": item.get("company_status", ""),
                        "country_of_origin": item.get("country_of_origin", ""),
                        "company_type": item.get("company_type", ""),
                        "registered_office_address": item.get("registered_office_address", ""),
                        "sic_codes": item.get("sic_codes", []),
                    })

                    if len(companies) >= max_results:
                        break

            # Check if there are more results available
            if data.get("items_per_page", 0) + data.get("start_index", 0) >= data.get("total_results", 0):
                break  # No more pages

            page += 1
            time.sleep(0.5)  # Small delay between requests

        except requests.exceptions.RequestException as e:
            print(f"  ⚠ Request error: {e}")
            break
        except json.JSONDecodeError:
            print(f"  ⚠ Invalid JSON response")
            break

    return companies[:max_results]


def run():
    """Run search-only mode using CH API."""
    print(f"\n  📊 Searching Companies House API...")

    # Get search queries from config
    queries = getattr(config, "NAME_QUERIES", []) or []
    if not queries:
        print("  ⚠ No NAME_QUERIES configured — using generic search")
        queries = ["limited"]  # Fallback

    print(f"  🔍 Using {len(queries)} search queries")

    all_companies = []
    seen_numbers = set()
    max_per_query = getattr(config, "MAX_COMPANIES", 500) // len(queries) if queries else 500

    # Run search for each query
    for i, query in enumerate(queries, 1):
        print(f"  [{i}/{len(queries)}] Searching for: {query}")
        results = _search_companies(query, max_results=max_per_query)

        # Dedup by company_number
        for company in results:
            company_number = company.get("company_number")
            if company_number not in seen_numbers:
                seen_numbers.add(company_number)
                all_companies.append(company)

        print(f"    ✓ Found {len(results)} companies (total: {len(all_companies)} unique)")

    # Save results to JSON file
    output_dir = getattr(config, "OUTPUT_DIR", "output")
    os.makedirs(output_dir, exist_ok=True)

    raw_path = os.path.join(output_dir, getattr(config, "RAW_JSON", "raw_companies.json"))
    with open(raw_path, "w") as f:
        json.dump(all_companies, f, indent=2)

    print(f"\n  ✅ Search complete: {len(all_companies)} companies")
    print(f"  💾 Saved → {raw_path}\n")
