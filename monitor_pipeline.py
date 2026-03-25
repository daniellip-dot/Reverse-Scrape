#!/usr/bin/env python3
"""
Real-time pipeline monitoring and log viewer.
Displays latest logs, cache status, and pipeline health.
"""

import os
import json
import sys
from datetime import datetime
from pathlib import Path

def get_latest_log():
    """Get path to latest log file."""
    log_dir = os.path.join(os.environ.get("OUTPUT_DIR", "."), "logs")
    if not os.path.exists(log_dir):
        return None

    log_files = [f for f in os.listdir(log_dir) if f.endswith(".log")]
    if not log_files:
        return None

    latest = sorted(log_files)[-1]
    return os.path.join(log_dir, latest)

def tail_log(n_lines=50):
    """Print last N lines of log file."""
    log_file = get_latest_log()
    if not log_file:
        print("❌ No log files found")
        return

    print(f"\n📋 Latest Log: {os.path.basename(log_file)}")
    print("=" * 70)

    with open(log_file, "r") as f:
        lines = f.readlines()
        for line in lines[-n_lines:]:
            line = line.rstrip()
            # Color code by level
            if "ERROR" in line:
                print(f"🔴 {line}")
            elif "WARNING" in line:
                print(f"🟡 {line}")
            elif "INFO" in line:
                print(f"🔵 {line}")
            elif "DEBUG" in line:
                print(f"⚪ {line}")
            else:
                print(line)

    print("=" * 70)

def show_cache_status():
    """Display cache statistics."""
    try:
        from pipeline_cache import get_pipeline_cache

        cache = get_pipeline_cache()
        stats = cache.get_cache_stats()

        print("\n💾 Cache Status")
        print("=" * 70)
        print(f"API Cache Items:  {stats['api_cache_items']}")
        print(f"CSV Exports:      {stats['csv_exports']}")
        print(f"Checkpoints:      {stats['result_cache_items']}")

        # List CSV files
        csv_files = cache.list_csv_exports()
        if csv_files:
            print("\nAvailable CSV Exports:")
            for csv_file in csv_files:
                print(f"  📄 {csv_file}")

        print("=" * 70)

    except Exception as e:
        print(f"❌ Error loading cache: {e}")

def show_pipeline_health():
    """Display overall pipeline health."""
    print("\n🏥 Pipeline Health Check")
    print("=" * 70)

    checks = {
        "Logging": False,
        "Caching": False,
    }

    # Check logging
    try:
        from pipeline_logger import get_pipeline_logger
        get_pipeline_logger()
        checks["Logging"] = True
    except:
        pass

    # Check caching
    try:
        from pipeline_cache import get_pipeline_cache
        get_pipeline_cache()
        checks["Caching"] = True
    except:
        pass

    for component, status in checks.items():
        symbol = "✅" if status else "❌"
        print(f"{symbol} {component}")

    all_healthy = all(checks.values())
    print("=" * 70)

    if all_healthy:
        print("🟢 All systems operational\n")
    else:
        print("🟡 Some systems offline\n")

    return all_healthy

def main():
    """Main monitoring dashboard."""
    print("\n" + "=" * 70)
    print("PIPELINE MONITORING DASHBOARD")
    print(f"Generated: {datetime.now().isoformat()}")
    print("=" * 70)

    show_pipeline_health()
    show_cache_status()
    tail_log(n_lines=30)

    print("\n💡 Tips:")
    print("  • Run this script periodically to monitor pipeline progress")
    print("  • Check logs for errors (🔴) and warnings (🟡)")
    print("  • CSV files are ready for download once exported")
    print("  • Cache speeds up re-runs and allows resumption")

if __name__ == "__main__":
    main()
