#!/usr/bin/env python3
"""
File Watcher for Continuous Validation

Monitors Python files for changes and runs validation continuously.
Gives you instant feedback as you code.

Usage:
    python3 watch_validation.py                    # Watch current directory
    python3 watch_validation.py --interval 2       # Check every 2 seconds
    python3 watch_validation.py --fast             # Fast checks only (imports+syntax)
    python3 watch_validation.py --all              # Full validation

Ctrl+C to stop watching.
"""

import os
import sys
import time
import subprocess
import argparse
from pathlib import Path
from datetime import datetime
from typing import Dict, Set


class FileWatcher:
    def __init__(self, watch_dir: str = ".", check_interval: float = 3.0, fast_mode: bool = True):
        self.watch_dir = Path(watch_dir).resolve()
        self.check_interval = check_interval
        self.fast_mode = fast_mode
        self.file_mtimes: Dict[str, float] = {}
        self.last_check_time = time.time()
        self.validation_running = False

    def get_python_files(self) -> Set[Path]:
        """Get all Python files in the watched directory."""
        py_files = set()

        # Skip these directories
        skip_dirs = {".git", "__pycache__", ".venv", "venv", ".pytest_cache"}

        for py_file in self.watch_dir.glob("**/*.py"):
            # Skip if in skip directory
            if any(skip_part in py_file.parts for skip_part in skip_dirs):
                continue
            py_files.add(py_file)

        return py_files

    def check_files(self) -> bool:
        """Check if any Python files have changed."""
        py_files = self.get_python_files()
        changed = False

        for py_file in py_files:
            try:
                mtime = py_file.stat().st_mtime
                if py_file not in self.file_mtimes:
                    self.file_mtimes[py_file] = mtime
                    changed = True
                elif self.file_mtimes[py_file] != mtime:
                    self.file_mtimes[py_file] = mtime
                    changed = True
            except FileNotFoundError:
                pass

        return changed

    def run_validation(self) -> bool:
        """Run validation checks."""
        if self.validation_running:
            return True

        self.validation_running = True

        try:
            if self.fast_mode:
                # Fast: imports + syntax only
                cmd = ["python3", "validate_deployment.py", "--imports", "--syntax"]
            else:
                # Full: all checks
                cmd = ["python3", "validate_deployment.py"]

            result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

            print(f"\n[{datetime.now().strftime('%H:%M:%S')}] Validation check...")

            if result.returncode == 0:
                print("✅ All checks passed!")
            else:
                print("❌ Validation failed!")
                if result.stdout:
                    print(result.stdout[-500:])  # Show last 500 chars

            return result.returncode == 0

        except subprocess.TimeoutExpired:
            print("⏱️  Validation timeout (took too long)")
            return False
        except Exception as e:
            print(f"⚠️  Error running validation: {e}")
            return False
        finally:
            self.validation_running = False

    def watch(self):
        """Start watching for changes."""
        print("="*70)
        print(f"📁 File Watcher Active")
        print(f"📂 Watching: {self.watch_dir}")
        print(f"⏱️  Check interval: {self.check_interval}s")
        print(f"🚀 Mode: {'Fast (imports+syntax)' if self.fast_mode else 'Full validation'}")
        print("="*70)
        print("\nCtrl+C to stop\n")

        # Initial file scan
        self.get_python_files()

        try:
            while True:
                time.sleep(self.check_interval)

                if self.check_files():
                    self.run_validation()

        except KeyboardInterrupt:
            print("\n\n👋 File watcher stopped")
            sys.exit(0)


def main():
    parser = argparse.ArgumentParser(
        description="Watch Python files and run continuous validation"
    )
    parser.add_argument(
        "--dir",
        default=".",
        help="Directory to watch (default: current directory)"
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=3.0,
        help="Check interval in seconds (default: 3.0)"
    )
    parser.add_argument(
        "--fast",
        action="store_true",
        default=True,
        help="Fast mode: imports+syntax only (default)"
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Full validation mode (slow, comprehensive)"
    )

    args = parser.parse_args()

    # Determine mode
    fast_mode = not args.all

    watcher = FileWatcher(
        watch_dir=args.dir,
        check_interval=args.interval,
        fast_mode=fast_mode
    )

    watcher.watch()


if __name__ == "__main__":
    main()
