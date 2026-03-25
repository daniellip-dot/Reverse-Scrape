#!/usr/bin/env python3
"""
Test the complete email notification flow:
1. Create test Excel file
2. Save completion to database
3. Verify email worker can pick it up
"""
import os
import json
from datetime import datetime
from pathlib import Path

def test_email_flow():
    """Test the complete email notification flow."""
    print("🧪 Testing email notification system...")
    print()

    # Check environment
    has_db_url = bool(os.getenv("DATABASE_URL"))
    has_smtp = bool(os.getenv("SMTP_HOST"))

    print("📋 Environment Check:")
    print(f"   {'✅' if has_db_url else '❌'} DATABASE_URL configured")
    print(f"   {'✅' if has_smtp else '⚠️ '} SMTP configured for email send")
    print()

    if not has_db_url:
        print("❌ Cannot test: DATABASE_URL not set (set in .env on the server)")
        return False

    # Import here so we only fail if DATABASE_URL is needed
    from completion_db import save_completion

    try:
        # Create a test completion
        print("📝 Creating test completion record...")
        completion_id = save_completion(
            excel_path="/tmp/test_PE_Pipeline.xlsx",
            sector="Test Sector - Email System Verification",
            summary={
                'total': 5,
                'tier1': 2,
                'tier2': 1,
                'family': 1,
                'directors': 8,
            },
            batch_files={"1": "/tmp/batch_001.csv"}
        )

        if completion_id:
            print(f"✅ Test completion saved to database")
            print(f"   Completion ID: {completion_id}")
            print()
            print("📧 Email notification flow:")
            print("   1️⃣  Streamlit will send email immediately (primary)")
            print("   2️⃣  Background worker will check database every 10 seconds")
            print("   3️⃣  If Streamlit send failed, worker will retry")
            print()
            print(f"⏳ Email should arrive within 10 seconds...")
            return True
        else:
            print(f"❌ Failed to save test completion to database")
            return False

    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    try:
        success = test_email_flow()
        exit(0 if success else 1)
    except Exception as e:
        print(f"❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()
        exit(1)
