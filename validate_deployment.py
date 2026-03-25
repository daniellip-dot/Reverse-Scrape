#!/usr/bin/env python3
"""
Pre-Deployment Validation Script

Runs comprehensive checks before pushing to production:
- Import validation (all imports must be resolvable)
- Syntax validation (no Python errors)
- Pipeline integrity (required files, configurations)
- Code quality (detects stubs, incomplete implementations)
- Integration test (light end-to-end pipeline test)

Usage:
    python3 validate_deployment.py              # Run all checks
    python3 validate_deployment.py --imports    # Check imports only
    python3 validate_deployment.py --syntax     # Check syntax only
    python3 validate_deployment.py --pipeline   # Check pipeline integrity
    python3 validate_deployment.py --code       # Check code quality
"""

import os
import sys
import ast
import json
import importlib.util
from pathlib import Path
from typing import List, Tuple, Dict
import argparse


class ValidationResult:
    """Tracks validation results."""
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.warnings = 0
        self.errors: List[str] = []
        self.warnings_list: List[str] = []

    def add_pass(self, msg: str):
        self.passed += 1
        print(f"  ✅ {msg}")

    def add_fail(self, msg: str):
        self.failed += 1
        self.errors.append(msg)
        print(f"  ❌ {msg}")

    def add_warning(self, msg: str):
        self.warnings += 1
        self.warnings_list.append(msg)
        print(f"  ⚠️  {msg}")

    def summary(self) -> bool:
        """Print summary and return True if all passed."""
        print("\n" + "="*70)
        print(f"  Passed: {self.passed}  |  Failed: {self.failed}  |  Warnings: {self.warnings}")
        print("="*70)
        if self.failed > 0:
            print("\n🚨 DEPLOYMENT BLOCKED - Fix these errors before deploying:\n")
            for error in self.errors:
                print(f"  ❌ {error}")
            return False
        elif self.warnings > 0:
            print("\n⚠️  Warnings (review before deploying):\n")
            for warning in self.warnings_list:
                print(f"  ⚠️  {warning}")
            print("\n✅ All critical checks passed, but review warnings above.")
            return True
        else:
            print("\n✅ All validation checks passed! Safe to deploy.")
            return True


def validate_imports(result: ValidationResult):
    """Check that all imports in Python files are resolvable."""
    print("\n🔍 CHECKING IMPORTS...")

    repo_dir = Path(__file__).parent
    py_files = list(repo_dir.glob("*.py")) + list(repo_dir.glob("src/*.py"))

    # Optional modules that are gracefully handled with try-except in code
    optional_imports = {"competitor_services"}

    for py_file in sorted(py_files):
        if py_file.name.startswith("validate_"):
            continue

        try:
            with open(py_file) as f:
                tree = ast.parse(f.read(), filename=py_file.name)

            imports = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imports.append(alias.name)
                elif isinstance(node, ast.ImportFrom):
                    if node.module:
                        imports.append(node.module)

            # Check each import (skip built-ins and external packages)
            failed_imports = []
            for imp in set(imports):
                if imp.startswith(("_", ".")):  # local imports
                    continue
                if imp in optional_imports:  # Skip optional imports
                    continue
                try:
                    __import__(imp)
                except ImportError as e:
                    # Check if it's a local module
                    local_module = repo_dir / f"{imp}.py"
                    if not local_module.exists():
                        failed_imports.append(f"{py_file.name}: cannot import '{imp}' ({e})")

            if failed_imports:
                for error in failed_imports:
                    result.add_fail(error)
            else:
                result.add_pass(f"{py_file.name} — all imports valid")

        except SyntaxError as e:
            result.add_fail(f"{py_file.name} — syntax error: {e}")
        except Exception as e:
            result.add_warning(f"{py_file.name} — could not parse: {e}")


def validate_syntax(result: ValidationResult):
    """Check Python syntax in all files."""
    print("\n🔍 CHECKING SYNTAX...")

    repo_dir = Path(__file__).parent
    py_files = list(repo_dir.glob("*.py")) + list(repo_dir.glob("src/*.py"))

    for py_file in sorted(py_files):
        if py_file.name.startswith("validate_"):
            continue

        try:
            with open(py_file) as f:
                ast.parse(f.read(), filename=py_file.name)
            result.add_pass(f"{py_file.name} — syntax valid")
        except SyntaxError as e:
            result.add_fail(f"{py_file.name} — {e}")


def validate_code_quality(result: ValidationResult):
    """Check for incomplete implementations (stubs, TODOs without code)."""
    print("\n🔍 CHECKING CODE QUALITY...")

    repo_dir = Path(__file__).parent
    py_files = list(repo_dir.glob("*.py")) + list(repo_dir.glob("src/*.py"))

    for py_file in sorted(py_files):
        if py_file.name.startswith("validate_"):
            continue

        with open(py_file) as f:
            lines = f.readlines()

        # Check for functions that are just "pass"
        for i, line in enumerate(lines, 1):
            stripped = line.strip()

            # Look for run() functions with just pass
            if i < len(lines) - 1:
                if "def run(" in line or "def run():" in line:
                    # Check next non-empty, non-comment line
                    for j in range(i, min(i+5, len(lines))):
                        next_line = lines[j].strip()
                        if next_line and not next_line.startswith("#"):
                            if next_line == "pass":
                                result.add_fail(
                                    f"{py_file.name}:{i} — 'run()' function is just 'pass' (stub)")
                            break

            # Check for unresolved TODOs
            if "TODO:" in line and ("import" in line or "API" in line or "implement" in line.lower()):
                # Check if there's actual implementation
                if not any(line.startswith("#") for line in lines[i:min(i+3, len(lines))]):
                    result.add_warning(f"{py_file.name}:{i} — Unresolved TODO: {stripped[:60]}")

        result.add_pass(f"{py_file.name} — code quality OK")


def validate_pipeline_integrity(result: ValidationResult):
    """Check pipeline files and configuration exist."""
    print("\n🔍 CHECKING PIPELINE INTEGRITY...")

    repo_dir = Path(__file__).parent
    required_files = [
        "config.py",
        "ch_search.py",
        "ch_enrich.py",
        "ch_financials.py",
        "build_excel.py",
        "api_keys.py",
        "run.py",
    ]
    optional_files = [
        "ch_filter.py",  # Optional filtering module
    ]

    for filename in required_files:
        file_path = repo_dir / filename
        if file_path.exists():
            result.add_pass(f"Required file '{filename}' exists")
        else:
            result.add_fail(f"Required file '{filename}' MISSING")

    for filename in optional_files:
        file_path = repo_dir / filename
        if file_path.exists():
            result.add_pass(f"Optional file '{filename}' exists")
        # Don't fail if optional files are missing

    # Check config
    try:
        import config as cfg
        if hasattr(cfg, "OUTPUT_DIR"):
            result.add_pass("Configuration 'OUTPUT_DIR' defined")
        else:
            result.add_fail("Configuration 'OUTPUT_DIR' not defined in config.py")
    except Exception as e:
        result.add_fail(f"Could not load config: {e}")

    # Check output directory
    try:
        import config as cfg
        output_dir = Path(cfg.OUTPUT_DIR)
        output_dir.mkdir(parents=True, exist_ok=True)
        result.add_pass(f"Output directory '{cfg.OUTPUT_DIR}' accessible")
    except Exception as e:
        result.add_fail(f"Output directory error: {e}")


def validate_integration(result: ValidationResult):
    """Light integration test - verify pipeline can initialize."""
    print("\n🔍 CHECKING INTEGRATION (light test)...")

    try:
        # Try to import key modules
        import config as cfg
        result.add_pass("✓ config imports successfully")

        import api_keys
        result.add_pass("✓ api_keys imports successfully")

        import ch_search
        result.add_pass("✓ ch_search imports successfully")

        try:
            import ch_filter
            result.add_pass("✓ ch_filter imports successfully")
        except ImportError:
            result.add_warning("⚠️  ch_filter not available (optional module)")

        import ch_enrich
        result.add_pass("✓ ch_enrich imports successfully")

        import ch_financials
        result.add_pass("✓ ch_financials imports successfully")

        import build_excel
        result.add_pass("✓ build_excel imports successfully")

        # Verify ch_search has run() function
        if hasattr(ch_search, 'run'):
            result.add_pass("✓ ch_search.run() function exists")
        else:
            result.add_fail("ch_search.run() function NOT FOUND")

        # Verify ch_enrich has run() function
        if hasattr(ch_enrich, 'run'):
            result.add_pass("✓ ch_enrich.run() function exists")
        else:
            result.add_fail("ch_enrich.run() function NOT FOUND")

        # Verify ch_financials has run() function
        if hasattr(ch_financials, 'run'):
            result.add_pass("✓ ch_financials.run() function exists")
        else:
            result.add_fail("ch_financials.run() function NOT FOUND")

    except ImportError as e:
        result.add_fail(f"Integration test failed: {e}")
    except Exception as e:
        result.add_fail(f"Integration test error: {e}")


def main():
    """Run validation checks."""
    parser = argparse.ArgumentParser(
        description="Pre-deployment validation for companies-datascrape pipeline"
    )
    parser.add_argument("--imports", action="store_true", help="Check imports only")
    parser.add_argument("--syntax", action="store_true", help="Check syntax only")
    parser.add_argument("--pipeline", action="store_true", help="Check pipeline integrity only")
    parser.add_argument("--code", action="store_true", help="Check code quality only")
    parser.add_argument("--integration", action="store_true", help="Check integration only")

    args = parser.parse_args()

    result = ValidationResult()

    print("\n" + "="*70)
    print("  PRE-DEPLOYMENT VALIDATION")
    print("="*70)

    # Determine which checks to run
    all_checks = not any([
        args.imports, args.syntax, args.pipeline, args.code, args.integration
    ])

    if all_checks or args.imports:
        validate_imports(result)

    if all_checks or args.syntax:
        validate_syntax(result)

    if all_checks or args.code:
        validate_code_quality(result)

    if all_checks or args.pipeline:
        validate_pipeline_integrity(result)

    if all_checks or args.integration:
        validate_integration(result)

    # Print summary and exit with appropriate code
    passed = result.summary()
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
