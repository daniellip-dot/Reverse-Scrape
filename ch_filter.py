"""
ch_filter.py — Company filtering module

Filters out false positives and invalid companies from search results.
Currently filtering is done inline in run.py, but this module is kept
for backwards compatibility and potential future expansion.
"""


def filter_companies(companies, cfg):
    """
    Filter companies based on configuration rules.

    Args:
        companies: List of company dicts
        cfg: Configuration module with EXCLUDE_TERMS, INCLUDE_STEMS

    Returns:
        Filtered list of company dicts
    """
    if not companies:
        return []

    filtered = []
    for company in companies:
        company_name = company.get("company_name", "").lower()

        # Exclude if matches exclude terms
        if any(term in company_name for term in cfg.EXCLUDE_TERMS):
            continue

        # Exclude if matches excluded subsectors
        if hasattr(cfg, "EXCLUDE_SUBSECTORS"):
            if any(term in company_name for term in cfg.EXCLUDE_SUBSECTORS):
                continue

        # Include stems filter (if defined, only include matches)
        if hasattr(cfg, "INCLUDE_STEMS") and cfg.INCLUDE_STEMS:
            if not any(stem in company_name for stem in cfg.INCLUDE_STEMS):
                continue

        filtered.append(company)

    return filtered


if __name__ == "__main__":
    # Test stub
    print("✓ ch_filter.py loaded successfully")
