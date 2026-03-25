"""
Pipeline caching module for efficient data storage and resumption.
Stores cached API responses and exports results to user-friendly CSV format.
"""

import json
import csv
import os
import hashlib
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from pipeline_logger import get_module_logger

logger = get_module_logger("cache")


class PipelineCache:
    """Manages caching for pipeline runs and API responses."""

    def __init__(self, cache_dir: Optional[str] = None):
        """Initialize cache directory."""
        if cache_dir is None:
            cache_dir = os.path.join(os.environ.get("OUTPUT_DIR", "."), "cache")

        self.cache_dir = cache_dir
        os.makedirs(cache_dir, exist_ok=True)

        # Create subdirectories for different cache types
        self.api_cache_dir = os.path.join(cache_dir, "api_responses")
        self.result_cache_dir = os.path.join(cache_dir, "results")
        self.csv_export_dir = os.path.join(cache_dir, "csv_exports")

        for directory in [self.api_cache_dir, self.result_cache_dir, self.csv_export_dir]:
            os.makedirs(directory, exist_ok=True)

        logger.info(f"Cache initialized at {self.cache_dir}")

    def _hash_key(self, key: str) -> str:
        """Generate hash for cache key."""
        return hashlib.md5(key.encode()).hexdigest()

    def get_api_response(self, endpoint: str, params: Dict) -> Optional[Any]:
        """
        Get cached API response if available.

        Args:
            endpoint: API endpoint (e.g., "companies_house/search")
            params: Request parameters (will be hashed)

        Returns:
            Cached response or None if not found
        """
        key = f"{endpoint}:{json.dumps(params, sort_keys=True)}"
        hash_key = self._hash_key(key)
        cache_file = os.path.join(self.api_cache_dir, f"{hash_key}.json")

        if os.path.exists(cache_file):
            try:
                with open(cache_file) as f:
                    cached = json.load(f)
                    age_seconds = datetime.now().timestamp() - cached.get("timestamp", 0)
                    # Cache valid for 30 days
                    if age_seconds < 30 * 24 * 3600:
                        logger.debug(f"Cache hit: {endpoint}")
                        return cached["data"]
                    else:
                        logger.debug(f"Cache expired: {endpoint}")
                        os.remove(cache_file)
            except Exception as e:
                logger.warning(f"Error reading cache: {e}")

        return None

    def cache_api_response(self, endpoint: str, params: Dict, response: Any) -> None:
        """
        Cache an API response.

        Args:
            endpoint: API endpoint
            params: Request parameters
            response: Response data to cache
        """
        try:
            key = f"{endpoint}:{json.dumps(params, sort_keys=True)}"
            hash_key = self._hash_key(key)
            cache_file = os.path.join(self.api_cache_dir, f"{hash_key}.json")

            cache_data = {
                "endpoint": endpoint,
                "params": params,
                "data": response,
                "timestamp": datetime.now().timestamp()
            }

            with open(cache_file, "w") as f:
                json.dump(cache_data, f, indent=2)

            logger.debug(f"Cached response for {endpoint}")
        except Exception as e:
            logger.warning(f"Error caching response: {e}")

    def export_to_csv(self, data: List[Dict], filename: str) -> str:
        """
        Export list of dicts to CSV file.

        Args:
            data: List of dictionaries to export
            filename: Output filename (without path)

        Returns:
            Path to exported CSV file
        """
        try:
            if not data:
                logger.warning("No data to export to CSV")
                return ""

            csv_path = os.path.join(self.csv_export_dir, filename)

            # Get all unique keys from all dicts (handles varying schemas)
            fieldnames = set()
            for item in data:
                fieldnames.update(item.keys())

            fieldnames = sorted(list(fieldnames))

            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                writer.writeheader()
                for row in data:
                    # Convert nested dicts/lists to JSON strings for CSV
                    clean_row = {}
                    for key, value in row.items():
                        if isinstance(value, (dict, list)):
                            clean_row[key] = json.dumps(value)
                        elif value is None:
                            clean_row[key] = ""
                        else:
                            clean_row[key] = str(value)
                    writer.writerow(clean_row)

            logger.info(f"Exported {len(data)} records to {csv_path}")
            return csv_path

        except Exception as e:
            logger.error(f"Error exporting to CSV: {e}")
            return ""

    def get_checkpoint(self, checkpoint_name: str) -> Optional[Dict]:
        """
        Load a checkpoint for resuming work.

        Args:
            checkpoint_name: Name of checkpoint (e.g., "search_step")

        Returns:
            Checkpoint data or None
        """
        try:
            checkpoint_file = os.path.join(
                self.result_cache_dir, f"{checkpoint_name}_checkpoint.json"
            )
            if os.path.exists(checkpoint_file):
                with open(checkpoint_file) as f:
                    return json.load(f)
        except Exception as e:
            logger.warning(f"Error loading checkpoint {checkpoint_name}: {e}")

        return None

    def save_checkpoint(self, checkpoint_name: str, data: Dict) -> bool:
        """
        Save a checkpoint for resuming work.

        Args:
            checkpoint_name: Name of checkpoint
            data: Data to checkpoint

        Returns:
            True if successful
        """
        try:
            checkpoint_file = os.path.join(
                self.result_cache_dir, f"{checkpoint_name}_checkpoint.json"
            )
            with open(checkpoint_file, "w") as f:
                json.dump(data, f, indent=2)
            logger.info(f"Saved checkpoint: {checkpoint_name}")
            return True
        except Exception as e:
            logger.error(f"Error saving checkpoint {checkpoint_name}: {e}")
            return False

    def get_cache_stats(self) -> Dict[str, int]:
        """Get statistics about cached data."""
        stats = {
            "api_cache_items": len(os.listdir(self.api_cache_dir) or []),
            "result_cache_items": len(os.listdir(self.result_cache_dir) or []),
            "csv_exports": len(os.listdir(self.csv_export_dir) or []),
        }
        return stats

    def list_csv_exports(self) -> List[str]:
        """List all available CSV exports."""
        try:
            files = os.listdir(self.csv_export_dir)
            return sorted([f for f in files if f.endswith(".csv")])
        except Exception as e:
            logger.warning(f"Error listing CSV exports: {e}")
            return []


# Global cache instance
_pipeline_cache: Optional[PipelineCache] = None


def get_pipeline_cache() -> PipelineCache:
    """Get or create global pipeline cache."""
    global _pipeline_cache
    if _pipeline_cache is None:
        _pipeline_cache = PipelineCache()
    return _pipeline_cache
