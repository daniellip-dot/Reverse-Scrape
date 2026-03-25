"""
PostgreSQL Database Connection and Schema Management
Handles persistent progress tracking across server restarts
"""

import os
import psycopg2
from psycopg2 import pool, sql
from psycopg2.extras import RealDictCursor
import json
from datetime import datetime
from typing import Dict, Any, Optional

# Connection pool for efficient database access
_connection_pool = None


def get_connection():
    """Get a connection from the pool"""
    global _connection_pool

    if _connection_pool is None:
        db_url = os.getenv("DATABASE_URL")
        if not db_url:
            raise ValueError("DATABASE_URL environment variable not set")

        try:
            _connection_pool = psycopg2.pool.SimpleConnectionPool(
                1,  # minconn
                5,  # maxconn
                db_url,
            )
        except Exception as e:
            raise RuntimeError(f"Failed to create connection pool: {e}")

    return _connection_pool.getconn()


def return_connection(conn):
    """Return connection to the pool"""
    if _connection_pool:
        _connection_pool.putconn(conn)


def init_db():
    """Initialize database schema"""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # Create progress tracking table
            cur.execute("""
                CREATE TABLE IF NOT EXISTS pipeline_progress (
                    id SERIAL PRIMARY KEY,
                    session_id VARCHAR(50) UNIQUE NOT NULL,
                    status VARCHAR(50) DEFAULT 'initializing',
                    total_companies INTEGER DEFAULT 0,
                    processed INTEGER DEFAULT 0,
                    completed INTEGER DEFAULT 0,
                    failed INTEGER DEFAULT 0,
                    current_module VARCHAR(100),
                    started_at TIMESTAMP DEFAULT NOW(),
                    completed_at TIMESTAMP,
                    total_time_seconds FLOAT,
                    progress_data JSONB,  -- Store full progress details
                    created_at TIMESTAMP DEFAULT NOW(),
                    updated_at TIMESTAMP DEFAULT NOW()
                )
            """)

            # Create results table
            cur.execute("""
                CREATE TABLE IF NOT EXISTS completed_results (
                    id SERIAL PRIMARY KEY,
                    session_id VARCHAR(50) NOT NULL,
                    company_number VARCHAR(20),
                    company_name VARCHAR(255),
                    result_data JSONB,
                    completed_at TIMESTAMP DEFAULT NOW(),
                    FOREIGN KEY (session_id) REFERENCES pipeline_progress(session_id)
                )
            """)

            # Create error log table
            cur.execute("""
                CREATE TABLE IF NOT EXISTS error_log (
                    id SERIAL PRIMARY KEY,
                    session_id VARCHAR(50) NOT NULL,
                    company_number VARCHAR(20),
                    error_message TEXT,
                    error_timestamp TIMESTAMP DEFAULT NOW(),
                    FOREIGN KEY (session_id) REFERENCES pipeline_progress(session_id)
                )
            """)

            # Create indexes for fast lookups
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_pipeline_session_id
                ON pipeline_progress(session_id)
            """)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_completed_results_session_id
                ON completed_results(session_id)
            """)
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_error_log_session_id
                ON error_log(session_id)
            """)

            conn.commit()
            print("✅ Database schema initialized")
    except Exception as e:
        conn.rollback()
        print(f"⚠️ Database initialization error: {e}")
        raise
    finally:
        return_connection(conn)


def save_progress(session_id: str, progress: Dict[str, Any]) -> None:
    """Save or update progress in database"""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            # Check if session exists
            cur.execute("SELECT id FROM pipeline_progress WHERE session_id = %s", (session_id,))
            exists = cur.fetchone()

            progress_json = json.dumps(progress)

            if exists:
                # Update existing
                cur.execute("""
                    UPDATE pipeline_progress SET
                        status = %s,
                        total_companies = %s,
                        processed = %s,
                        completed = %s,
                        failed = %s,
                        current_module = %s,
                        progress_data = %s,
                        updated_at = NOW()
                    WHERE session_id = %s
                """, (
                    progress.get("status"),
                    progress.get("total_companies", 0),
                    progress.get("processed", 0),
                    progress.get("completed", 0),
                    progress.get("failed", 0),
                    progress.get("current_module"),
                    progress_json,
                    session_id,
                ))
            else:
                # Insert new
                cur.execute("""
                    INSERT INTO pipeline_progress
                    (session_id, status, total_companies, processed, completed, failed, current_module, progress_data)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """, (
                    session_id,
                    progress.get("status", "initializing"),
                    progress.get("total_companies", 0),
                    progress.get("processed", 0),
                    progress.get("completed", 0),
                    progress.get("failed", 0),
                    progress.get("current_module"),
                    progress_json,
                ))

            conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"⚠️ Error saving progress: {e}")
    finally:
        return_connection(conn)


def get_progress(session_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve progress from database"""
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT * FROM pipeline_progress WHERE session_id = %s
            """, (session_id,))
            result = cur.fetchone()

            if result:
                # Merge progress_data back into main record
                progress_data = json.loads(result["progress_data"]) if result["progress_data"] else {}
                return {
                    **dict(result),
                    **progress_data  # Merge JSONB data
                }
            return None
    except Exception as e:
        print(f"⚠️ Error retrieving progress: {e}")
        return None
    finally:
        return_connection(conn)


def get_latest_progress() -> Optional[Dict[str, Any]]:
    """Get the most recent progress session"""
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT * FROM pipeline_progress
                ORDER BY updated_at DESC
                LIMIT 1
            """)
            result = cur.fetchone()

            if result:
                progress_data = json.loads(result["progress_data"]) if result["progress_data"] else {}
                return {
                    **dict(result),
                    **progress_data
                }
            return None
    except Exception as e:
        print(f"⚠️ Error retrieving latest progress: {e}")
        return None
    finally:
        return_connection(conn)


def add_result(session_id: str, company: Dict[str, Any]) -> None:
    """Add a completed company result"""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO completed_results (session_id, company_number, company_name, result_data)
                VALUES (%s, %s, %s, %s)
            """, (
                session_id,
                company.get("company_number"),
                company.get("company_name"),
                json.dumps(company),
            ))
            conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"⚠️ Error adding result: {e}")
    finally:
        return_connection(conn)


def add_error(session_id: str, company_number: str, error: str) -> None:
    """Log an error"""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO error_log (session_id, company_number, error_message)
                VALUES (%s, %s, %s)
            """, (
                session_id,
                company_number,
                error,
            ))
            conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"⚠️ Error logging error: {e}")
    finally:
        return_connection(conn)


def get_results(session_id: str) -> list:
    """Get all completed results for a session"""
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT * FROM completed_results
                WHERE session_id = %s
                ORDER BY completed_at DESC
            """, (session_id,))
            return [dict(row) for row in cur.fetchall()]
    except Exception as e:
        print(f"⚠️ Error retrieving results: {e}")
        return []
    finally:
        return_connection(conn)


def mark_complete(session_id: str, total_time: float) -> None:
    """Mark a pipeline as complete"""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE pipeline_progress SET
                    status = 'complete',
                    completed_at = NOW(),
                    total_time_seconds = %s,
                    updated_at = NOW()
                WHERE session_id = %s
            """, (total_time, session_id))
            conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"⚠️ Error marking complete: {e}")
    finally:
        return_connection(conn)


def create_search_history_table() -> None:
    """Create search history table if it doesn't exist"""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS search_history (
                    id SERIAL PRIMARY KEY,
                    query TEXT NOT NULL,
                    sector VARCHAR(100),
                    location VARCHAR(100),
                    params JSONB,
                    timestamp TIMESTAMP DEFAULT NOW(),
                    deployment_id VARCHAR(100),
                    status VARCHAR(50) DEFAULT 'running',
                    created_at TIMESTAMP DEFAULT NOW()
                )
            """)

            # Create index for faster lookups
            cur.execute("""
                CREATE INDEX IF NOT EXISTS idx_search_history_created_at
                ON search_history(created_at DESC)
            """)

            conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"⚠️ Error creating search history table: {e}")
    finally:
        return_connection(conn)


def add_search(query: str, params: Dict[str, Any], deployment_id: str = None) -> None:
    """Add a search to history"""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO search_history (query, sector, location, params, deployment_id)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                query,
                params.get("sector"),
                params.get("location"),
                json.dumps(params),
                deployment_id,
            ))
            conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"⚠️ Error adding search to history: {e}")
    finally:
        return_connection(conn)


def get_search_history(limit: int = 50) -> list:
    """Get recent search history"""
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT * FROM search_history
                ORDER BY created_at DESC
                LIMIT %s
            """, (limit,))
            results = cur.fetchall()
            # Handle JSONB params - PostgreSQL returns them as dict, not string
            processed_results = []
            for row in results:
                row_dict = dict(row)
                # Ensure params is a dict, not a string
                if "params" in row_dict and isinstance(row_dict["params"], str):
                    try:
                        row_dict["params"] = json.loads(row_dict["params"])
                    except (json.JSONDecodeError, TypeError):
                        row_dict["params"] = {}
                elif "params" not in row_dict or row_dict["params"] is None:
                    row_dict["params"] = {}
                processed_results.append(row_dict)
            return processed_results
    except Exception as e:
        print(f"⚠️ Error retrieving search history: {e}")
        return []
    finally:
        return_connection(conn)


def update_search_status(deployment_id: str, status: str) -> None:
    """Update search status by deployment ID"""
    if not deployment_id:
        return
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE search_history SET
                    status = %s
                WHERE deployment_id = %s
            """, (status, deployment_id))
            conn.commit()
    except Exception as e:
        conn.rollback()
        print(f"⚠️ Error updating search status: {e}")
    finally:
        return_connection(conn)


def get_latest_search() -> Optional[Dict[str, Any]]:
    """Get the most recent search from history (for cron job auto-discovery)"""
    conn = get_connection()
    try:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT * FROM search_history
                ORDER BY created_at DESC
                LIMIT 1
            """)
            result = cur.fetchone()
            if result:
                # Parse params if stored as JSON
                params = result.get("params")
                if isinstance(params, str):
                    params = json.loads(params)
                return {
                    "query": result.get("query"),
                    "sector": result.get("sector"),
                    "params": params,
                    "created_at": result.get("created_at"),
                }
            return None
    except Exception as e:
        print(f"⚠️ Error retrieving latest search: {e}")
        return None
    finally:
        return_connection(conn)
