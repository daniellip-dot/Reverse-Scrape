"""Build local SQLite database of Companies House companies."""
import os
import sys
import sqlite3
import json
import zipfile
from pathlib import Path


def build(output_path="data/companies_house.db"):
    """Build SQLite database from bulk CSV files."""
    print(f"\n  Building Companies House database at {output_path}...")
    
    db_dir = os.path.dirname(output_path)
    os.makedirs(db_dir, exist_ok=True)
    
    conn = sqlite3.connect(output_path)
    cursor = conn.cursor()
    
    # Create table
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS companies (
            company_number TEXT PRIMARY KEY,
            company_name TEXT,
            sic_codes TEXT,
            status TEXT,
            incorporation_date TEXT,
            registered_address TEXT
        )
    """)
    
    # Try to find and extract bulk CSV files
    dataset_path = Path("datasets/uk_companies_full")
    if dataset_path.exists():
        zip_files = sorted(dataset_path.glob("BasicCompanyData-*.zip"))
        for i, zf in enumerate(zip_files, 1):
            print(f"    Processing {zf.name} ({i}/{len(zip_files)})...")
            try:
                with zipfile.ZipFile(zf) as z:
                    csv_files = [f for f in z.namelist() if f.endswith('.csv')]
                    for csv_file in csv_files:
                        with z.open(csv_file) as f:
                            lines = f.read().decode('utf-8', errors='ignore').split('\n')
                            for line in lines[1:]:  # Skip header
                                if not line.strip():
                                    continue
                                parts = line.split(',')
                                if len(parts) >= 4:
                                    try:
                                        cursor.execute("""
                                            INSERT OR IGNORE INTO companies 
                                            (company_number, company_name, status, sic_codes)
                                            VALUES (?, ?, ?, ?)
                                        """, (parts[0], parts[1], parts[3], parts[4] if len(parts) > 4 else ""))
                                    except:
                                        pass
                conn.commit()
            except Exception as e:
                print(f"      ⚠ Error processing {zf.name}: {e}")
    
    # Get stats
    cursor.execute("SELECT COUNT(*) FROM companies")
    count = cursor.fetchone()[0]
    cursor.execute("SELECT COUNT(DISTINCT status) FROM companies")
    statuses = cursor.fetchone()[0]
    
    conn.close()
    
    print(f"  ✅ Database built: {count:,} companies, {statuses} status types")
    print(f"     Size: {os.path.getsize(output_path) / (1024*1024):.1f} MB")
    return output_path


if __name__ == "__main__":
    if "--stats" in sys.argv:
        try:
            conn = sqlite3.connect("data/companies_house.db")
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM companies")
            print(f"  Database has {cursor.fetchone()[0]:,} companies")
            conn.close()
        except:
            print("  Database not found")
    else:
        build()
