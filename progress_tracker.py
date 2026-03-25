#!/usr/bin/env python3
"""
Progress Tracking for Parallel Pipeline
Streams results and progress updates to Streamlit in real-time
Primary: PostgreSQL database (persistent across server restarts)
Fallback: JSON files (for local development)
"""

import json
import os
from pathlib import Path
from datetime import datetime
from typing import Dict, Any, List

# Try to import database module (may not be available in all environments)
try:
    from db import (
        init_db, save_progress, get_progress, get_latest_progress,
        add_result, add_error, mark_complete, update_search_status
    )
    DB_AVAILABLE = True
except ImportError:
    DB_AVAILABLE = False


class ProgressTracker:
    """Tracks pipeline progress and streams updates"""

    def __init__(self, session_id: str = None):
        self.session_id = session_id or datetime.now().strftime("%Y%m%d_%H%M%S")

        # Try multiple storage locations for reliability on ephemeral filesystems
        storage_dirs = [
            Path(".streamlit") / "progress",  # Streamlit managed directory
            Path(".progress"),                 # App root (more stable)
            Path("cache"),                     # Original location
        ]

        self.progress_dir = None
        for storage_dir in storage_dirs:
            try:
                storage_dir.mkdir(parents=True, exist_ok=True)
                self.progress_dir = storage_dir
                break
            except Exception:
                continue

        if not self.progress_dir:
            self.progress_dir = Path("cache")
            self.progress_dir.mkdir(parents=True, exist_ok=True)

        self.progress_file = self.progress_dir / f"progress_{self.session_id}.json"
        self.results_file = self.progress_dir / f"results_{self.session_id}.json"

        # Also maintain a "current" symlink for faster lookup
        self.current_progress_file = self.progress_dir / "current_progress.json"

        # Initialize progress file
        self.progress = {
            "session_id": self.session_id,
            "started_at": datetime.now().isoformat(),
            "status": "initializing",
            "total_companies": 0,
            "processed": 0,
            "completed": 0,
            "failed": 0,
            "current_module": None,
            "completed_results": [],
            "error_log": [],
        }
        self._save()

    def set_total(self, count: int) -> None:
        """Set total number of companies to process"""
        self.progress["total_companies"] = count
        self._save()

    def start_module(self, module_name: str) -> None:
        """Mark start of a new enrichment module"""
        self.progress["current_module"] = module_name
        self.progress["status"] = f"processing_{module_name}"
        self._save()

    def update_progress(self, processed: int, completed: int, failed: int = 0) -> None:
        """Update processing progress"""
        self.progress["processed"] = processed
        self.progress["completed"] = completed
        self.progress["failed"] = failed
        self._save()

    def add_result(self, company: Dict[str, Any]) -> None:
        """Add a completed company result"""
        result = {
            "company_number": company.get("company_number"),
            "company_name": company.get("company_name"),
            "completed_at": datetime.now().isoformat(),
        }
        self.progress["completed_results"].append(result)
        self.progress["completed"] = len(self.progress["completed_results"])
        self._save()

    def add_error(self, company_number: str, error: str) -> None:
        """Log an error"""
        self.progress["error_log"].append(
            {"company": company_number, "error": error, "timestamp": datetime.now().isoformat()}
        )
        self.progress["failed"] = len(self.progress["error_log"])
        self._save()

    def mark_complete(self, total_time: float) -> None:
        """Mark pipeline as complete"""
        self.progress["status"] = "complete"
        self.progress["completed_at"] = datetime.now().isoformat()
        self.progress["total_time_seconds"] = total_time
        self._save()

    def get_progress(self) -> Dict[str, Any]:
        """Get current progress"""
        return self.progress.copy()

    def _save(self) -> None:
        """Save progress to database (primary) or files (fallback)"""
        # Try database first (persistent across restarts)
        if DB_AVAILABLE:
            try:
                save_progress(self.session_id, self.progress)
                return  # Success, don't need files
            except Exception as e:
                print(f"⚠️ Database save failed, falling back to files: {e}")

        # Fallback: save to files
        errors = []

        # Try to save to primary location
        try:
            with open(self.progress_file, "w") as f:
                json.dump(self.progress, f, indent=2)
        except Exception as e:
            errors.append(str(e))

        # Always save to "current" file for quick lookup
        try:
            with open(self.current_progress_file, "w") as f:
                json.dump(self.progress, f, indent=2)
        except Exception as e:
            errors.append(f"current: {str(e)}")

        if errors and len(errors) == 2:  # Both failed
            print(f"⚠ Error saving progress: {'; '.join(errors)}")

    @staticmethod
    def get_latest_progress() -> Dict[str, Any]:
        """Get the most recent progress (from database or files)"""

        # Try database first (primary source of truth)
        if DB_AVAILABLE:
            try:
                progress = get_latest_progress()
                if progress:
                    return progress
            except Exception as e:
                print(f"⚠️ Database read failed, falling back to files: {e}")

        # Fallback: try multiple storage locations
        search_dirs = [
            Path(".streamlit") / "progress",
            Path(".progress"),
            Path("cache"),
        ]

        # First, try to read from "current" pointer (fastest)
        for search_dir in search_dirs:
            current_file = search_dir / "current_progress.json"
            if current_file.exists():
                try:
                    with open(current_file) as f:
                        return json.load(f)
                except Exception:
                    pass

        # Fallback: search for most recent progress file
        for search_dir in search_dirs:
            if not search_dir.exists():
                continue

            progress_files = list(search_dir.glob("progress_*.json"))
            if not progress_files:
                continue

            try:
                # Get the most recent file
                latest = max(progress_files, key=lambda p: p.stat().st_mtime)
                with open(latest) as f:
                    return json.load(f)
            except Exception:
                continue

        return None


def format_progress_for_streamlit(progress: Dict[str, Any]) -> str:
    """Format progress for display in Streamlit"""
    if not progress:
        return "No active search"

    total = progress.get("total_companies", 0)
    completed = progress.get("completed", 0)
    failed = progress.get("failed", 0)
    module = progress.get("current_module", "starting")

    if total == 0:
        return "Initializing..."

    percent = (completed / total * 100) if total > 0 else 0

    return f"**{module}** • {completed}/{total} companies ({percent:.0f}%) • ⏱️ {failed} errors"
