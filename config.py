"""Configuration management."""
import os

# ============================================================================
# REQUIRED PIPELINE CONFIGURATION
# ============================================================================

# Output directory for all pipeline results
OUTPUT_DIR = os.environ.get("OUTPUT_DIR", "output")

# JSON file names (must be in OUTPUT_DIR)
RAW_JSON = "raw_companies.json"
FILTERED_JSON = "filtered_companies.json"
ENRICHED_JSON = "enriched_companies.json"
EXCEL_OUTPUT = "pe_pipeline_results.xlsx"

# ============================================================================
# SECTOR CONFIGURATION (for SIC discovery)
# ============================================================================

SECTOR_LABEL = os.environ.get("SECTOR", "default")
SIC_CODES = []  # Auto-populated by sic_discovery.py
NAME_QUERIES = []

# ============================================================================
# FILTERING CONFIGURATION
# ============================================================================

EXCLUDE_TERMS = ["group plc", "listed", "holding co"]
EXCLUDE_SUBSECTORS = []
INCLUDE_STEMS = []  # Empty = include all

# ============================================================================
# PIPELINE LIMITS (None = process all, int = cap)
# ============================================================================

FINANCIALS_TOP_N = None
CONTACT_ENRICH_TOP_N = None
SELL_SIGNALS_TOP_N = None
CONTRACTS_TOP_N = None
DIGITAL_TOP_N = None
ACCREDITATIONS_TOP_N = None
BOLT_ON_TOP_N = None

# ============================================================================
# ENVIRONMENT VARIABLES
# ============================================================================

def get_config():
    """Load configuration from environment or config file."""
    return {
        "region": os.environ.get("SECTOR_REGION", ""),
        "min_revenue": os.environ.get("SECTOR_MIN_REVENUE", ""),
        "notify_email": os.environ.get("NOTIFY_EMAIL", ""),
        "output_dir": OUTPUT_DIR,
    }
