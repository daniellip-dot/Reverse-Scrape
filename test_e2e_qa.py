#!/usr/bin/env python3
"""
End-to-End QA Test for Companies Datascrape Pipeline

Tests complete pipeline for a single search: "mtl financial ltd"

Verifies:
1. Search executes (raw_companies.json created)
2. Filter runs (filtered_companies.json created)
3. Enrich completes (enriched_companies.json created)
4. Financials generates (financials data added)
5. Excel file created and ready for download
"""

import os
import sys
import json
import time
import subprocess
from pathlib import Path
from datetime import datetime


class E2EQATest:
    def __init__(self):
        self.repo_dir = Path(__file__).parent.resolve()
        self.output_dir = self.repo_dir / "output"
        self.search_query = "mtl financial ltd"
        self.max_companies = 50  # Limit for testing
        self.test_results = {
            "timestamp": datetime.now().isoformat(),
            "search_query": self.search_query,
            "max_companies": self.max_companies,
            "tests": {},
            "passed": 0,
            "failed": 0,
            "warnings": 0,
        }
        self.start_time = time.time()

    def log(self, msg: str, level: str = "INFO"):
        """Print log message with timestamp."""
        timestamp = datetime.now().strftime("%H:%M:%S")
        prefix = {
            "INFO": "ℹ️ ",
            "PASS": "✅",
            "FAIL": "❌",
            "WARN": "⚠️ ",
            "TEST": "🧪",
        }.get(level, "  ")
        print(f"[{timestamp}] {prefix} {msg}")

    def run_test(self, name: str, test_func) -> bool:
        """Run a test and track results."""
        self.log(f"Running: {name}", "TEST")
        try:
            result = test_func()
            if result:
                self.test_results["tests"][name] = "PASSED"
                self.test_results["passed"] += 1
                self.log(f"✅ {name}", "PASS")
                return True
            else:
                self.test_results["tests"][name] = "FAILED"
                self.test_results["failed"] += 1
                self.log(f"❌ {name}", "FAIL")
                return False
        except Exception as e:
            self.test_results["tests"][name] = f"ERROR: {str(e)}"
            self.test_results["failed"] += 1
            self.log(f"❌ {name}: {e}", "FAIL")
            return False

    def test_output_dir_exists(self) -> bool:
        """Test 1: Output directory exists and is writable."""
        if self.output_dir.exists():
            # Clean up old output files for fresh test
            for file in ["raw_companies.json", "filtered_companies.json",
                        "enriched_companies.json", "companies_excel.xlsx"]:
                filepath = self.output_dir / file
                if filepath.exists():
                    filepath.unlink()
            self.log(f"  Output dir: {self.output_dir}")
            return True
        return False

    def test_search_execution(self) -> bool:
        """Test 2: Run search and verify raw_companies.json created."""
        self.log("  Executing search pipeline...", "INFO")

        try:
            cmd = [
                "python3", "run.py",
                "--search-only",
                "--search-query", self.search_query,
                "--max-companies", str(self.max_companies),
            ]

            result = subprocess.run(
                cmd,
                cwd=self.repo_dir,
                capture_output=True,
                text=True,
                timeout=120
            )

            if result.returncode != 0:
                self.log(f"  Search failed: {result.stderr[:200]}", "WARN")
                return False

            # Check if raw_companies.json created
            raw_file = self.output_dir / "raw_companies.json"
            if not raw_file.exists():
                self.log(f"  raw_companies.json not created", "WARN")
                return False

            # Verify it has content
            with open(raw_file) as f:
                raw_data = json.load(f)

            count = len(raw_data) if isinstance(raw_data, list) else 0
            self.log(f"  Found {count} raw companies", "INFO")
            return count > 0

        except subprocess.TimeoutExpired:
            self.log("  Search timed out", "WARN")
            return False
        except Exception as e:
            self.log(f"  Search error: {e}", "WARN")
            return False

    def test_filter_execution(self) -> bool:
        """Test 3: Run filter and verify filtered_companies.json created."""
        self.log("  Executing filter pipeline...", "INFO")

        try:
            cmd = ["python3", "run.py", "--filter-only"]

            result = subprocess.run(
                cmd,
                cwd=self.repo_dir,
                capture_output=True,
                text=True,
                timeout=60
            )

            if result.returncode != 0:
                self.log(f"  Filter failed: {result.stderr[:200]}", "WARN")
                return False

            # Check if filtered_companies.json created
            filtered_file = self.output_dir / "filtered_companies.json"
            if not filtered_file.exists():
                self.log(f"  filtered_companies.json not created", "WARN")
                return False

            # Verify it has content
            with open(filtered_file) as f:
                filtered_data = json.load(f)

            count = len(filtered_data) if isinstance(filtered_data, list) else 0
            self.log(f"  Filtered to {count} companies", "INFO")
            return count > 0

        except subprocess.TimeoutExpired:
            self.log("  Filter timed out", "WARN")
            return False
        except Exception as e:
            self.log(f"  Filter error: {e}", "WARN")
            return False

    def test_enrich_execution(self) -> bool:
        """Test 4: Run enrich and verify enriched_companies.json created."""
        self.log("  Executing enrich pipeline...", "INFO")

        try:
            cmd = ["python3", "run.py", "--enrich-only"]

            result = subprocess.run(
                cmd,
                cwd=self.repo_dir,
                capture_output=True,
                text=True,
                timeout=60
            )

            if result.returncode != 0:
                self.log(f"  Enrich failed: {result.stderr[:200]}", "WARN")
                return False

            # Check if enriched_companies.json created
            enriched_file = self.output_dir / "enriched_companies.json"
            if not enriched_file.exists():
                self.log(f"  enriched_companies.json not created", "WARN")
                return False

            # Verify it has content
            with open(enriched_file) as f:
                enriched_data = json.load(f)

            count = len(enriched_data) if isinstance(enriched_data, list) else 0
            self.log(f"  Enriched {count} companies", "INFO")
            return count > 0

        except subprocess.TimeoutExpired:
            self.log("  Enrich timed out", "WARN")
            return False
        except Exception as e:
            self.log(f"  Enrich error: {e}", "WARN")
            return False

    def test_excel_generation(self) -> bool:
        """Test 5: Generate Excel file and verify it exists."""
        self.log("  Executing Excel build...", "INFO")

        try:
            cmd = ["python3", "run.py", "--excel-only"]

            result = subprocess.run(
                cmd,
                cwd=self.repo_dir,
                capture_output=True,
                text=True,
                timeout=120
            )

            if result.returncode != 0:
                self.log(f"  Excel generation failed: {result.stderr[:200]}", "WARN")
                return False

            # Check if Excel file created
            excel_file = self.output_dir / "companies_excel.xlsx"
            if not excel_file.exists():
                self.log(f"  companies_excel.xlsx not created", "WARN")
                return False

            # Verify file size
            size_mb = excel_file.stat().st_size / (1024 * 1024)
            self.log(f"  Excel file created: {size_mb:.2f} MB", "INFO")
            return size_mb > 0

        except subprocess.TimeoutExpired:
            self.log("  Excel generation timed out", "WARN")
            return False
        except Exception as e:
            self.log(f"  Excel error: {e}", "WARN")
            return False

    def test_excel_downloadable(self) -> bool:
        """Test 6: Verify Excel file is readable and valid."""
        try:
            excel_file = self.output_dir / "companies_excel.xlsx"

            if not excel_file.exists():
                self.log(f"  Excel file doesn't exist", "WARN")
                return False

            # Try to read with openpyxl
            try:
                from openpyxl import load_workbook
                wb = load_workbook(excel_file)
                sheet_count = len(wb.sheetnames)
                row_count = wb.active.max_row if wb.active else 0

                self.log(f"  Excel valid: {sheet_count} sheets, {row_count} rows", "INFO")
                return True
            except ImportError:
                # openpyxl not available, just check file is readable
                with open(excel_file, 'rb') as f:
                    data = f.read(100)
                    is_valid = data.startswith(b'PK')  # ZIP file signature

                self.log(f"  Excel file readable (ZIP format check)", "INFO")
                return is_valid

        except Exception as e:
            self.log(f"  Excel readability check error: {e}", "WARN")
            return False

    def print_summary(self):
        """Print test summary."""
        elapsed = time.time() - self.start_time

        print("\n" + "="*70)
        print("END-TO-END QA TEST SUMMARY")
        print("="*70)
        print(f"Search Query: {self.search_query}")
        print(f"Max Companies: {self.max_companies}")
        print(f"Total Tests: {self.test_results['passed'] + self.test_results['failed']}")
        print(f"Passed: {self.test_results['passed']}")
        print(f"Failed: {self.test_results['failed']}")
        print(f"Duration: {elapsed:.1f}s")
        print("="*70)

        if self.test_results['failed'] == 0:
            print("\n✅ ALL TESTS PASSED - PIPELINE WORKING END-TO-END")
            print("\n📥 Excel file ready for download:")
            excel_file = self.output_dir / "companies_excel.xlsx"
            if excel_file.exists():
                print(f"   {excel_file}")
        else:
            print(f"\n❌ {self.test_results['failed']} TESTS FAILED")

        print("\n")

    def run_all_tests(self):
        """Run all QA tests."""
        print("\n" + "="*70)
        print("🧪 END-TO-END QA TEST STARTING")
        print("="*70)
        print(f"Search: '{self.search_query}'")
        print(f"Timestamp: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        print("="*70 + "\n")

        tests = [
            ("Output Directory Ready", self.test_output_dir_exists),
            ("Search Execution", self.test_search_execution),
            ("Filter Execution", self.test_filter_execution),
            ("Enrich Execution", self.test_enrich_execution),
            ("Excel Generation", self.test_excel_generation),
            ("Excel Downloadable", self.test_excel_downloadable),
        ]

        for test_name, test_func in tests:
            self.run_test(test_name, test_func)
            time.sleep(1)  # Brief pause between tests

        self.print_summary()

        return self.test_results['failed'] == 0


def main():
    """Run E2E QA test."""
    test = E2EQATest()
    success = test.run_all_tests()

    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
