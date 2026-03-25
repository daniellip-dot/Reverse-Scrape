"""
Background email worker - monitors for completed pipeline runs and sends notifications.
Runs independently from Streamlit to ensure emails send even if app is refreshed/restarted.
Uses shared database for reliable cross-service communication.
"""
import json
import time
import logging
from pathlib import Path
from datetime import datetime
from notify import send_completion_email
from completion_db import get_pending_completions, mark_email_sent, mark_error

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Database is now used for tracking (see completion_db.py)


def check_and_send_emails():
    """Check database for pending completions and send emails."""
    emails_sent = 0

    # Get pending completions from database
    pending = get_pending_completions()

    if not pending:
        return 0

    for completion in pending:
        completion_id = completion['completion_id']

        try:
            logger.info(f"Processing completion: {completion_id}")
            logger.info(f"  Sector: {completion.get('sector', 'Unknown')}")
            logger.info(f"  Excel: {completion.get('excel_path', 'N/A')}")

            # Send email with metadata
            success = send_completion_email(
                excel_path=completion.get('excel_path', ''),
                sector=completion.get('sector', 'Companies Search'),
                summary=completion.get('summary'),
                batch_files=completion.get('batch_files')
            )

            if success:
                logger.info(f"✅ Email sent for {completion_id}")
                emails_sent += 1
                mark_email_sent(completion_id)
            else:
                logger.warning(f"⚠️  Email failed for {completion_id} - will retry next cycle")
                mark_error(completion_id, "Email send failed")

        except Exception as e:
            logger.error(f"Error processing {completion_id}: {e}")
            mark_error(completion_id, str(e))

    return emails_sent


def main():
    """Main worker loop - continuously monitor for completions."""
    logger.info("🚀 Email Worker Started - Monitoring database for pending completions")
    logger.info("Using shared database (completions.db) for cross-service communication")

    check_interval = 10  # Check every 10 seconds

    try:
        while True:
            try:
                emails_sent = check_and_send_emails()
                if emails_sent > 0:
                    logger.info(f"📧 Sent {emails_sent} email(s) in this check")

                time.sleep(check_interval)

            except Exception as e:
                logger.error(f"Error in check loop: {e}")
                time.sleep(check_interval)

    except KeyboardInterrupt:
        logger.info("⏹️  Worker stopped")


if __name__ == "__main__":
    main()
