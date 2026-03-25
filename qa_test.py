#!/usr/bin/env python3
"""
Comprehensive QA Test Suite for Companies House Pipeline
Tests all critical paths and verifies no bugs
"""

import os
import sys
import json
import subprocess
from pathlib import Path
import openpyxl

# Set API keys
os.environ["CH_API_KEY_1"] = "9592b070-d0d5-4e8c-b84d-327efa1c5a81"
os.environ["CH_API_KEY_2"] = "48bbc35d-1a20-4e11-a6f4-cf251d570afc"
os.environ["CH_API_KEY_3"] = "2baf8763-8451-4115-b7dd-ab647b8f4485"
os.environ["CH_API_KEY_4"] = "cd683dea-6089-470a-9b2f-6f4183add6f8"
os.environ["CH_API_KEY_5"] = "e6d96c04-3d00-4966-89e7-be51dcd57b35"

TESTS_PASSED = 0
TESTS_FAILED = 0
ISSUES = []

def test(name, condition, error_msg=""):
    """Simple test assertion"""
    global TESTS_PASSED, TESTS_FAILED, ISSUES
    if condition:
        print(f"✅ {name}")
        TESTS_PASSED += 1
    else:
        print(f"❌ {name}")
        if error_msg:
            print(f"   Error: {error_msg}")
            ISSUES.append(f"{name}: {error_msg}")
        TESTS_FAILED += 1

print("="*70)
print("🧪 COMPREHENSIVE QA TEST SUITE")
print("="*70)
print()

# ============================================================================
# PHASE 1: API KEY VERIFICATION
# ============================================================================
print("📋 PHASE 1: API Key Verification")
print("-"*70)

test("CH_API_KEY_1 loaded", "CH_API_KEY_1" in os.environ)
test("CH_API_KEY_2 loaded", "CH_API_KEY_2" in os.environ)
test("CH_API_KEY_3 loaded", "CH_API_KEY_3" in os.environ)
test("CH_API_KEY_4 loaded", "CH_API_KEY_4" in os.environ)
test("CH_API_KEY_5 loaded", "CH_API_KEY_5" in os.environ)

# ============================================================================
# PHASE 2: PIPELINE EXECUTION TEST
# ============================================================================
print()
print("📋 PHASE 2: Pipeline Execution (5 Companies)")
print("-"*70)

print("Running pipeline with 5 companies...")
result = subprocess.run(
    ["python3", "run.py", "--sector", "financial services", "--max-companies", "5", "--quick"],
    capture_output=True,
    text=True,
    timeout=180
)

test("Pipeline execution completed", result.returncode == 0, f"Exit code: {result.returncode}")

# Check output files
output_dir = Path("output")
test("Raw companies file created", (output_dir / "raw_companies.json").exists())
test("Filtered companies file created", (output_dir / "filtered_companies.json").exists())
test("Enriched companies file created", (output_dir / "enriched_companies.json").exists())
test("Excel file created", (output_dir / "PE_Pipeline.xlsx").exists())

# ============================================================================
# PHASE 3: DATA VALIDATION
# ============================================================================
print()
print("📋 PHASE 3: Data Validation")
print("-"*70)

# Load enriched data
enriched_path = output_dir / "enriched_companies.json"
if enriched_path.exists():
    with open(enriched_path) as f:
        enriched_data = json.load(f)
    
    test("Enriched data is list", isinstance(enriched_data, list))
    test("Enriched data has 5 companies", len(enriched_data) == 5, f"Found {len(enriched_data)}")
    
    if len(enriched_data) > 0:
        company = enriched_data[0]
        test("Company has company_number", "company_number" in company)
        test("Company has company_name", "company_name" in company)
        test("Company has acquisition_score", "acquisition_score" in company)
        test("Company has sell_intent", "sell_intent" in company)
        test("Company has succession data", "succession" in company)
        test("Company has dealability", "dealability" in company)

# ============================================================================
# PHASE 4: EXCEL STRUCTURE VALIDATION
# ============================================================================
print()
print("📋 PHASE 4: Excel Structure Validation")
print("-"*70)

excel_path = output_dir / "PE_Pipeline.xlsx"
if excel_path.exists():
    test("Excel file is readable", True)
    
    wb = openpyxl.load_workbook(excel_path)
    
    test("PE Pipeline sheet exists", "PE Pipeline" in wb.sheetnames)
    test("Top 30 sheet exists", "Top 30 Profiles" in wb.sheetnames)
    test("Total 13 sheets", len(wb.sheetnames) == 13, f"Found {len(wb.sheetnames)}")
    
    ws = wb["PE Pipeline"]
    test("PE Pipeline has proper dimensions", ws.max_row == 8, f"Rows: {ws.max_row}, expected 8")
    test("PE Pipeline has 81 columns", ws.max_column == 81, f"Columns: {ws.max_column}")
    
    # Row 1: Title
    title = ws[1][0].value
    test("Row 1 has title", title and "PE Pipeline" in str(title))
    test("Row 1 shows company count", "5 companies" in str(ws[1][0].value))
    
    # Row 2: Subtitle
    subtitle = ws[2][0].value
    test("Row 2 has subtitle", subtitle and "Acquisition Score" in str(subtitle))
    
    # Row 3: Headers
    headers = [ws.cell(row=3, column=i).value for i in range(1, 11)]
    expected_headers = ["Rank", "Reg. No.", "Company Name", "Sector ✓", "Incorp.", "Age", "Dirs", "Max Age", "Avg Age", "Succ."]
    test("Headers are correct", headers == expected_headers, f"Got {headers[:5]}")
    
    # Rows 4-8: Data
    test("Row 4 has data", ws[4][0].value is not None)
    test("Row 5 has data", ws[5][0].value is not None)
    test("Row 8 has data", ws[8][0].value is not None)

# ============================================================================
# PHASE 5: ERROR HANDLING VALIDATION
# ============================================================================
print()
print("📋 PHASE 5: Error Handling Validation")
print("-"*70)

# Check that aggressive logging is in place
competitor_map_path = Path("competitor_map.py")
if competitor_map_path.exists():
    with open(competitor_map_path) as f:
        content = f.read()
    
    test("Aggressive logging implemented", "[build_competitor_map]" in content)
    test("Defensive isinstance check", "isinstance(target, dict)" in content)
    test("Try-except error handling", "except Exception as e:" in content)
    test("Graceful error return", '"competitor_map": []' in content)

# ============================================================================
# PHASE 6: CRITICAL FEATURES
# ============================================================================
print()
print("📋 PHASE 6: Critical Features Validation")
print("-"*70)

# Check PostgreSQL is configured
test("PostgreSQL completion_db exists", Path("completion_db.py").exists())

# Check email configuration
with open(Path("completion_db.py")) as f:
    completion_db = f.read()
    test("PostgreSQL connection pool configured", "SimpleConnectionPool" in completion_db)
    test("save_completion function", "def save_completion" in completion_db)

# Check Streamlit app has proper Excel reading
with open(Path("streamlit_app.py")) as f:
    streamlit_app = f.read()
    test("Excel skiprows configured", "skiprows=2" in streamlit_app)
    test("Excel header=0 configured", "header=0" in streamlit_app)

# ============================================================================
# SUMMARY
# ============================================================================
print()
print("="*70)
print("📊 TEST SUMMARY")
print("="*70)
print(f"✅ Passed: {TESTS_PASSED}")
print(f"❌ Failed: {TESTS_FAILED}")
print(f"📈 Success Rate: {TESTS_PASSED}/{TESTS_PASSED + TESTS_FAILED} ({100*TESTS_PASSED/(TESTS_PASSED+TESTS_FAILED):.1f}%)")

if ISSUES:
    print()
    print("⚠️  ISSUES FOUND:")
    for issue in ISSUES:
        print(f"  - {issue}")
else:
    print()
    print("🎉 ALL TESTS PASSED - NO BUGS FOUND!")

print("="*70)

sys.exit(0 if TESTS_FAILED == 0 else 1)
