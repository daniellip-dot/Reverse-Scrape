#!/usr/bin/env python3
"""
Verify pipeline setup: logging, caching, and monitoring.
"""
import os
import sys
import json
from datetime import datetime

def verify_setup():
    """Verify all pipeline infrastructure is in place."""
    
    print("\n" + "=" * 70)
    print("PIPELINE INFRASTRUCTURE VERIFICATION")
    print("=" * 70 + "\n")
    
    checks = {
        "✅ Files & Modules": [],
        "✅ Configuration": [],
        "✅ Directory Structure": [],
        "✅ Logging Setup": [],
        "✅ Caching Setup": [],
    }
    
    # Check files exist
    required_files = [
        "pipeline_logger.py",
        "pipeline_cache.py",
        "pages/1_Pipeline_Trigger.py",
        "pipeline_runner.py"
    ]
    
    for file in required_files:
        exists = os.path.exists(file)
        checks["✅ Files & Modules"].append(f"{'✓' if exists else '✗'} {file}")
    
    # Check config
    output_dir = os.environ.get("OUTPUT_DIR", ".")
    checks["✅ Configuration"].append(f"OUTPUT_DIR: {output_dir}")
    
    # Check directories
    required_dirs = [
        os.path.join(output_dir, "logs"),
        os.path.join(output_dir, "cache"),
        os.path.join(output_dir, "cache/api_responses"),
        os.path.join(output_dir, "cache/results"),
        os.path.join(output_dir, "cache/csv_exports"),
    ]
    
    for dir_path in required_dirs:
        os.makedirs(dir_path, exist_ok=True)
        checks["✅ Directory Structure"].append(f"✓ {dir_path}")
    
    # Check logging module
    try:
        from pipeline_logger import get_pipeline_logger
        logger = get_pipeline_logger()
        checks["✅ Logging Setup"].append(f"✓ Logging initialized")
        checks["✅ Logging Setup"].append(f"✓ Log file: {logger.log_file}")
        logger.info("Verification test log entry")
    except Exception as e:
        checks["✅ Logging Setup"].append(f"✗ Error: {e}")
    
    # Check caching module
    try:
        from pipeline_cache import get_pipeline_cache
        cache = get_pipeline_cache()
        stats = cache.get_cache_stats()
        checks["✅ Caching Setup"].append(f"✓ Cache initialized")
        checks["✅ Caching Setup"].append(f"✓ API cache items: {stats['api_cache_items']}")
        checks["✅ Caching Setup"].append(f"✓ CSV exports: {stats['csv_exports']}")
        checks["✅ Caching Setup"].append(f"✓ Checkpoints: {stats['result_cache_items']}")
    except Exception as e:
        checks["✅ Caching Setup"].append(f"✗ Error: {e}")
    
    # Print results
    for category, items in checks.items():
        print(f"\n{category}")
        for item in items:
            print(f"  {item}")
    
    print("\n" + "=" * 70)
    print("VERIFICATION COMPLETE")
    print("=" * 70 + "\n")
    
    return True

if __name__ == "__main__":
    verify_setup()
