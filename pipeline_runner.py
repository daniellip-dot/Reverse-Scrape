#!/usr/bin/env python3
"""Cron job entry point for PE sourcing pipeline (Hetzner server)."""
import os
import sys
import subprocess
from datetime import datetime
from pipeline_logger import get_pipeline_logger

# Import database utilities for fetching latest search
try:
    from db import get_latest_search, init_db
    DB_AVAILABLE = True
except ImportError:
    DB_AVAILABLE = False


def run_pipeline():
    """Run the full PE sourcing pipeline."""

    # Initialize logging
    try:
        logger = get_pipeline_logger()
        logger.info("=" * 70)
        logger.info(f"PE Deal Sourcing Pipeline started at {datetime.now().isoformat()}")
        logger.info("=" * 70)
    except Exception as e:
        print(f"⚠ Warning: Could not initialize logging: {e}")
        logger = None

    # Ensure this runs on the server, not GitHub Actions
    if os.environ.get("GITHUB_ACTIONS") == "true":
        msg = "ERROR: Pipeline must run on the server, not GitHub Actions"
        print(f"❌ {msg}")
        if logger:
            logger.critical(msg)
        return 1

    print(f"\n{'='*70}")
    print(f"  PE Deal Sourcing Pipeline - {datetime.now().isoformat()}")
    print(f"{'='*70}\n")
    if logger:
        logger.info("Pipeline environment validated")

    # Get configuration from environment
    sector = os.environ.get("SECTOR", "").strip()
    search_query = os.environ.get("SEARCH_QUERY", "").strip()
    test_company = os.environ.get("TEST_COMPANY", "").strip()
    notify_email = os.environ.get("NOTIFY_EMAIL", "").strip()

    # If no explicit configuration, try to fetch latest search from database
    if not sector and not search_query and not test_company and DB_AVAILABLE:
        print("\n  📚 No explicit configuration found, checking database for latest search...")
        try:
            init_db()  # Ensure database is initialized
            latest_search = get_latest_search()
            if latest_search:
                if latest_search.get("query"):
                    search_query = latest_search["query"]
                    print(f"  ✅ Using latest search query: '{search_query}'")
                elif latest_search.get("sector"):
                    sector = latest_search["sector"]
                    print(f"  ✅ Using latest sector: '{sector}'")
            else:
                print("  ⚠️  No previous searches found in database")
        except Exception as e:
            print(f"  ⚠️  Could not fetch from database: {e}")

    # Require at least one configuration source
    if not sector and not search_query and not test_company:
        msg = "ERROR: No configuration found. Set SECTOR, SEARCH_QUERY, or TEST_COMPANY environment variable, or run a search in Streamlit first"
        print(f"❌ {msg}")
        if logger:
            logger.critical(msg)
        return 1

    # Count API keys (CH_API_KEY_1, CH_API_KEY_2, CH_API_KEY_3, etc.)
    key_count = 0
    for i in range(1, 10):
        key_name = f"CH_API_KEY_{i}" if i > 1 else "CH_API_KEY_1"
        if os.environ.get(key_name):
            key_count += 1

    print(f"  Configuration:")
    print(f"    Sector:       {sector or '(empty - auto-detect from search)'}")
    print(f"    Search Query: {search_query or '(not provided)'}")
    print(f"    Test Company: {test_company or '(not set)'}")
    print(f"    Notify Email: {notify_email or '(none)'}")
    print(f"    API Keys:     {key_count} configured")

    if key_count == 0:
        print(f"\n  ❌ ERROR: No API keys found!")
        print(f"  Expected: CH_API_KEY_1, CH_API_KEY_2, CH_API_KEY_3, etc.")
        print(f"  Fix: Set environment variables in .env on the server")
        return 1

    print()

    # Build command for run.py
    cmd = [
        "python3", "run.py",
        "--max-companies", "5000",  # Hetzner server capacity
    ]

    # Add search query (for intelligent discovery) if provided
    if search_query and not test_company:
        cmd.extend(["--search-query", search_query])
    # Otherwise add sector if provided
    elif sector and not test_company:
        cmd.extend(["--sector", sector])

    # Add specific company if testing
    if test_company:
        cmd.extend(["--companies", test_company])
        print(f"  🧪 TEST MODE: Processing {test_company}")
    else:
        if search_query:
            print(f"  📊 PRODUCTION MODE: Processing search='{search_query}'")
        else:
            print(f"  📊 PRODUCTION MODE: Processing sector='{sector or 'all'}'")

    # Add notification if configured
    if notify_email:
        cmd.extend(["--notify-email", notify_email])

    print(f"\n  Command: {' '.join(cmd)}\n")

    # Execute pipeline
    try:
        if logger:
            logger.info(f"Executing command: {' '.join(cmd)}")
        result = subprocess.run(cmd)

        if result.returncode == 0:
            msg = "Pipeline completed successfully"
            print(f"\n  ✅ {msg}")
            if logger:
                logger.info(msg)
            return 0
        else:
            msg = f"Pipeline failed with exit code {result.returncode}"
            print(f"\n  ❌ {msg}")
            if logger:
                logger.error(msg)
            return result.returncode

    except Exception as e:
        msg = f"Error executing pipeline: {e}"
        print(f"\n  ❌ {msg}")
        if logger:
            logger.exception(msg)
        return 1


if __name__ == "__main__":
    sys.exit(run_pipeline())
