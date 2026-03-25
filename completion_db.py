"""
Shared completion database for cross-service communication.
Handles pipeline completion tracking between Streamlit app and email worker.
Uses PostgreSQL for reliability across services.
"""
import os
import json
import psycopg2
from psycopg2 import pool, extras
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

# PostgreSQL connection pool
_connection_pool = None

def get_connection():
    """Get a connection from the PostgreSQL pool."""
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
            logger.info("✅ PostgreSQL connection pool created")
        except Exception as e:
            logger.error(f"❌ Failed to create connection pool: {e}")
            raise

    return _connection_pool.getconn()

def return_connection(conn):
    """Return connection to the pool."""
    if _connection_pool:
        _connection_pool.putconn(conn)

def init_db():
    """Initialize completion tracking database."""
    try:
        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            CREATE TABLE IF NOT EXISTS completions (
                id SERIAL PRIMARY KEY,
                completion_id TEXT UNIQUE NOT NULL,
                excel_path TEXT,
                sector TEXT,
                summary JSONB,
                batch_files JSONB,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                email_sent INTEGER DEFAULT 0,
                email_sent_at TIMESTAMP,
                processed_at TIMESTAMP,
                error_message TEXT
            )
        """)

        # Create index for faster queries
        cursor.execute("""
            CREATE INDEX IF NOT EXISTS idx_completions_email_sent
            ON completions(email_sent)
        """)

        conn.commit()
        cursor.close()
        return_connection(conn)
        logger.info("✅ Completion database initialized (PostgreSQL)")
        return True
    except Exception as e:
        logger.error(f"❌ Failed to init DB: {e}")
        return False


def save_completion(excel_path="", sector="", summary=None, batch_files=None):
    """
    Save pipeline completion to database.
    Called by Streamlit when pipeline finishes.
    """
    try:
        conn = get_connection()
        cursor = conn.cursor()

        completion_id = datetime.now().strftime("%Y%m%d_%H%M%S_%f")

        cursor.execute("""
            INSERT INTO completions
            (completion_id, excel_path, sector, summary, batch_files)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            completion_id,
            excel_path,
            sector,
            json.dumps(summary or {}),
            json.dumps(batch_files or {})
        ))

        conn.commit()
        cursor.close()
        return_connection(conn)

        logger.info(f"✅ Saved completion to DB: {completion_id}")
        return completion_id
    except Exception as e:
        logger.error(f"❌ Failed to save completion: {e}")
        return None


def get_pending_completions():
    """
    Get all pending completions that haven't been emailed yet.
    Called by background email worker.
    """
    try:
        conn = get_connection()
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)

        cursor.execute("""
            SELECT * FROM completions
            WHERE email_sent = 0
            ORDER BY created_at ASC
            LIMIT 10
        """)

        rows = cursor.fetchall()
        cursor.close()
        return_connection(conn)

        completions = []
        for row in rows:
            completions.append({
                'id': row['id'],
                'completion_id': row['completion_id'],
                'excel_path': row['excel_path'],
                'sector': row['sector'],
                'summary': row['summary'] if isinstance(row['summary'], dict) else json.loads(row['summary'] or '{}'),
                'batch_files': row['batch_files'] if isinstance(row['batch_files'], dict) else json.loads(row['batch_files'] or '{}'),
                'created_at': row['created_at']
            })

        return completions
    except Exception as e:
        logger.error(f"❌ Failed to get pending completions: {e}")
        return []


def mark_email_sent(completion_id):
    """Mark completion as email-sent in database."""
    try:
        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE completions
            SET email_sent = 1, email_sent_at = CURRENT_TIMESTAMP
            WHERE completion_id = %s
        """, (completion_id,))

        conn.commit()
        cursor.close()
        return_connection(conn)

        logger.info(f"✅ Marked as email sent: {completion_id}")
        return True
    except Exception as e:
        logger.error(f"❌ Failed to mark as sent: {e}")
        return False


def mark_error(completion_id, error_msg):
    """Mark completion with error status."""
    try:
        conn = get_connection()
        cursor = conn.cursor()

        cursor.execute("""
            UPDATE completions
            SET error_message = %s, processed_at = CURRENT_TIMESTAMP
            WHERE completion_id = %s
        """, (error_msg, completion_id))

        conn.commit()
        cursor.close()
        return_connection(conn)

        logger.error(f"❌ Marked error for {completion_id}: {error_msg}")
        return True
    except Exception as e:
        logger.error(f"❌ Failed to mark error: {e}")
        return False


# Initialize on import
init_db()
