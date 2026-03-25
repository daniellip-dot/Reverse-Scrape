"""Local database lookup helpers."""
import os
import sqlite3


_DB_PATH = os.path.join(os.path.dirname(__file__), "data", "companies_house.db")


def db_available():
    """Check if local SQLite database exists."""
    return os.path.exists(_DB_PATH)


def get_company_profile(company_number):
    """Look up company profile from local database."""
    if not db_available():
        return None
    
    try:
        conn = sqlite3.connect(_DB_PATH)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT company_number, company_name, status, sic_codes, incorporation_date, registered_address
            FROM companies WHERE company_number = ?
        """, (company_number,))
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return {
                "company_number": row[0],
                "company_name": row[1],
                "company_status": row[2],
                "sic_codes": row[3].split(",") if row[3] else [],
                "date_of_creation": row[4],
                "registered_office_address": {"address_line_1": row[5] or ""}
            }
    except Exception as e:
        print(f"  ⚠ DB lookup error: {e}")
    
    return None


def search_companies(filters=None):
    """Search companies in local database."""
    filters = filters or {}
    if not db_available():
        return []
    
    try:
        conn = sqlite3.connect(_DB_PATH)
        cursor = conn.cursor()
        
        query = "SELECT company_number, company_name, status FROM companies WHERE 1=1"
        params = []
        
        if filters.get("status"):
            query += " AND status = ?"
            params.append(filters["status"])
        
        if filters.get("sic_code"):
            query += " AND sic_codes LIKE ?"
            params.append(f"%{filters['sic_code']}%")
        
        limit = filters.get("limit", 1000)
        query += f" LIMIT {limit}"
        
        cursor.execute(query, params)
        rows = cursor.fetchall()
        conn.close()
        
        return [{"company_number": r[0], "company_name": r[1], "status": r[2]} for r in rows]
    except Exception as e:
        print(f"  ⚠ DB search error: {e}")
    
    return []
