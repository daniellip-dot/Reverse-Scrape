"""Email notification helper for pipeline completion."""
import os
import json
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path
from datetime import datetime


def _get_email_config():
    """
    Get email configuration from environment variables.

    SendGrid SMTP (current setup):
      SMTP_HOST       = smtp.sendgrid.net
      SMTP_PORT       = 587
      SENDER_EMAIL    = "apikey"          (literal SMTP login username for SendGrid)
      SENDER_PASSWORD = SG.xxxx...        (SendGrid API key used as SMTP password)
      FROM_EMAIL      = verified sender   (e.g. mrdanielvlipinski@gmail.com)
                        Falls back to NOTIFY_EMAIL if not set.
      NOTIFY_EMAIL    = recipient address

    Gmail SMTP:
      SENDER_EMAIL    = the actual gmail address (used for both login and From header)
    """
    smtp_host    = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    sender_login = os.environ.get("SENDER_EMAIL", "")   # SMTP auth username
    notify_email = os.environ.get("NOTIFY_EMAIL", "")

    # SendGrid uses "apikey" as the SMTP username but requires a verified sender
    # address in the From header. We look for FROM_EMAIL first, then fall back
    # to NOTIFY_EMAIL so that something sensible is always used.
    is_sendgrid = "sendgrid" in smtp_host.lower()
    if is_sendgrid:
        from_email = (
            os.environ.get("FROM_EMAIL", "").strip()
            or notify_email
            or sender_login
        )
    else:
        from_email = (
            os.environ.get("FROM_EMAIL", "").strip()
            or sender_login
        )

    return {
        "smtp_host":       smtp_host,
        "smtp_port":       int(os.environ.get("SMTP_PORT", "587")),
        "sender_login":    sender_login,   # SMTP auth username
        "sender_password": os.environ.get("SENDER_PASSWORD", ""),
        "from_email":      from_email,     # From: header
        "recipient_email": notify_email,
    }


def send_completion_email(excel_path="", sector="", summary=None, batch_files=None):
    """
    Send completion email with Excel file attached.

    Args:
        excel_path: Path to the Excel file to attach
        sector: Sector name for email subject
        summary: Dict with summary stats (total, tier1, tier2, etc.)
        batch_files: Dict of batch files to include info
    """
    config = _get_email_config()

    if not config["recipient_email"]:
        print("  WARNING: NOTIFY_EMAIL not set - skipping email notification")
        return False

    if not config["sender_login"] or not config["sender_password"]:
        print("  WARNING: SENDER_EMAIL or SENDER_PASSWORD not set - skipping email")
        return False

    if not config["from_email"]:
        print("  WARNING: No From address resolved - skipping email")
        return False

    try:
        subject = f"Pipeline Complete: {sector} Search Results"

        stats_text = ""
        if summary:
            stats_text = f"""
Pipeline Summary:
- Total companies: {summary.get('total', 0)}
- Tier 1 prospects: {summary.get('tier1', 0)}
- Tier 2 prospects: {summary.get('tier2', 0)}
- Family businesses: {summary.get('family', 0)}
- Total directors: {summary.get('directors', 0)}
"""

        batch_text = ""
        if batch_files:
            batch_text = f"\nBatch Files Generated: {len(batch_files)} file(s) ready for download\n"

        body = f"""Your companies search and enrichment pipeline has completed successfully.

Sector: {sector}
{stats_text}
{batch_text}
The Excel results file is attached to this email.
You can also download it directly from the Streamlit application.

Best regards,
PE Pipeline
"""

        msg = MIMEMultipart()
        msg["From"]    = config["from_email"]
        msg["To"]      = config["recipient_email"]
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        # Attach Excel file if provided and exists
        if excel_path and Path(excel_path).exists():
            file_size_mb = Path(excel_path).stat().st_size / (1024 * 1024)
            if file_size_mb <= 25:
                try:
                    with open(excel_path, "rb") as attachment:
                        part = MIMEBase("application", "octet-stream")
                        part.set_payload(attachment.read())
                    encoders.encode_base64(part)
                    part.add_header(
                        "Content-Disposition",
                        f'attachment; filename="{Path(excel_path).name}"',
                    )
                    msg.attach(part)
                    print(f"  Attaching Excel file: {Path(excel_path).name} ({file_size_mb:.1f} MB)")
                except Exception as e:
                    print(f"  WARNING: Could not attach Excel file: {e}")
            else:
                print(f"  Excel file too large ({file_size_mb:.1f} MB) to attach - sending without attachment")

        server = smtplib.SMTP(config["smtp_host"], config["smtp_port"])
        server.starttls()
        server.login(config["sender_login"], config["sender_password"])
        server.send_message(msg)
        server.quit()

        print(f"  Completion email sent to {config['recipient_email']} (from: {config['from_email']})")
        return True

    except Exception as e:
        print(f"  WARNING: Email notification failed: {e}")
        import traceback
        traceback.print_exc()
        return False


def send_notification(subject, body, recipient=None):
    """Send a generic notification email."""
    config = _get_email_config()
    recipient = recipient or config["recipient_email"]

    if not recipient or not config["sender_login"] or not config["sender_password"]:
        print("  WARNING: Email configuration incomplete - skipping notification")
        return False

    try:
        msg = MIMEText(body)
        msg["Subject"] = subject
        msg["From"]    = config["from_email"]
        msg["To"]      = recipient

        server = smtplib.SMTP(config["smtp_host"], config["smtp_port"])
        server.starttls()
        server.login(config["sender_login"], config["sender_password"])
        server.send_message(msg)
        server.quit()

        print(f"  Notification sent to {recipient}")
        return True
    except Exception as e:
        print(f"  WARNING: Notification failed: {e}")
        return False


def save_completion_metadata(excel_path="", sector="", summary=None, batch_files=None):
    """
    Save pipeline completion metadata to file for background worker to process.
    Decouples email sending from Streamlit session.
    """
    try:
        completions_dir = Path("./pipeline_completions")
        completions_dir.mkdir(exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        completion_file = completions_dir / f"completion_{timestamp}.json"

        metadata = {
            "excel_path":  excel_path,
            "sector":      sector,
            "summary":     summary or {},
            "batch_files": batch_files or {},
            "created_at":  datetime.now().isoformat(),
            "status":      "pending",
        }

        with open(completion_file, "w") as f:
            json.dump(metadata, f, indent=2)

        print(f"  Completion metadata saved: {completion_file.name}")
        print(f"  Background worker will send email automatically")
        return True

    except Exception as e:
        print(f"  WARNING: Failed to save completion metadata: {e}")
        return False
