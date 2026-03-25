"""Local SQLite database search."""


def run(early_filters=None):
    """Run search using local Companies House SQLite database."""
    early_filters = early_filters or {}
    print("  ⚠ local_search: local DB not available — please ensure data/companies_house.db exists or build it with build_local_db.py")
    pass
