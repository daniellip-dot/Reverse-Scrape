"""
Fully Functional Streamlit App with Batch Processing and Real Pipeline Integration

Features:
- Real batch processing with individual batch downloads
- Enrichment toggle integration with run.py flags
- Real-time progress tracking
- Memory management within 2GB limit
- Combined Excel download after completion
"""

import streamlit as st
import subprocess
import os
import json
import pandas as pd
import time
from pathlib import Path
from datetime import datetime
import tempfile
from ch_key_monitor import format_stats
from notify import send_completion_email, save_completion_metadata
from completion_db import save_completion, mark_email_sent
import shutil
from config import OUTPUT_DIR as CONFIG_OUTPUT_DIR

# ============================================================================
# PAGE CONFIGURATION
# ============================================================================

st.set_page_config(
    page_title="Smart Search - Batch Processor",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============================================================================
# PERSISTENCE FUNCTIONS
# ============================================================================

# Use the same OUTPUT_DIR as the pipeline (from config.py)
OUTPUT_DIR = Path(CONFIG_OUTPUT_DIR)
SEARCHES_METADATA_FILE = OUTPUT_DIR / ".searches_metadata.json"

def ensure_searches_dir():
    """Ensure output directory exists."""
    OUTPUT_DIR.mkdir(exist_ok=True, parents=True)

def load_searches_from_disk():
    """Load active searches from disk to restore across page refreshes."""
    ensure_searches_dir()
    if SEARCHES_METADATA_FILE.exists():
        try:
            with open(SEARCHES_METADATA_FILE, "r") as f:
                return json.load(f)
        except Exception as e:
            print(f"Error loading searches metadata: {e}")
            return {}
    return {}

def save_searches_to_disk(searches_dict):
    """Save active searches to disk for persistence across page refreshes."""
    ensure_searches_dir()
    try:
        with open(SEARCHES_METADATA_FILE, "w") as f:
            json.dump(searches_dict, f, indent=2)
    except Exception as e:
        print(f"Error saving searches metadata: {e}")

# ============================================================================
# SESSION STATE INITIALIZATION
# ============================================================================

if "processing" not in st.session_state:
    st.session_state.processing = False
if "batch_files" not in st.session_state:
    st.session_state.batch_files = {}
if "combined_file" not in st.session_state:
    st.session_state.combined_file = None
if "process_log" not in st.session_state:
    st.session_state.process_log = []
if "active_searches" not in st.session_state:
    # Load from disk to restore searches that survived page refresh
    st.session_state.active_searches = load_searches_from_disk()
    # Log loaded searches for debugging
    if st.session_state.active_searches:
        print(f"✅ Loaded {len(st.session_state.active_searches)} searches from disk")
if "current_search_id" not in st.session_state:
    st.session_state.current_search_id = None

# ============================================================================
# SIDEBAR: CONFIGURATION
# ============================================================================

st.sidebar.title("⚙️ Search Configuration")

with st.sidebar.expander("🔍 Search Settings", expanded=True):
    search_query = st.text_area(
        "What are you looking for?",
        placeholder="E.g., 'I want to find waste management companies in London with revenue over £5M'",
        height=80,
        key="search_query_sidebar"
    )

    max_companies = st.number_input(
        "Max companies to process",
        min_value=5,
        max_value=50000,
        value=5000,
        step=100,
        key="max_companies_sidebar"
    )

with st.sidebar.expander("📊 Enrichment Options", expanded=True):
    st.markdown("**Select enrichment steps and sub-options:**")
    enrichment_toggles = {}

    # ── 4b. ACCOUNTS OCR ──────────────────────────────────────────────
    st.markdown("**💰 Financial Data (Step 4b-4c)**")
    with st.container():
        enrichment_toggles["accounts_ocr"] = st.checkbox(
            "📊 Accounts OCR",
            value=True,
            help="Extract P&L, balance sheet from filed PDFs",
            key="enrichment_accounts_ocr"
        )
        if enrichment_toggles["accounts_ocr"]:
            st.caption("✓ P&L Extraction • Balance Sheet • Cash Flow")

        enrichment_toggles["employee_data"] = st.checkbox(
            "👥 Employee Data (FTE)",
            value=False,
            help="Extract headcount, FTE, staff costs",
            key="enrichment_employee_data"
        )
        if enrichment_toggles["employee_data"]:
            st.caption("✓ Employee Count • FTE Calc • Staff Cost Ratio")

    st.divider()

    # ── 5. CONTACTS ──────────────────────────────────────────────────
    st.markdown("**👥 Contact Intelligence (Step 5)**")
    with st.container():
        enrichment_toggles["contacts"] = st.checkbox(
            "📋 Contact Enrichment",
            value=True,
            help="Directors, officers, employees + email inference",
            key="enrichment_contacts"
        )
        if enrichment_toggles["contacts"]:
            st.caption("✓ Directors & Officers • Employee Emails • LinkedIn")

    st.divider()

    # ── 6. SELL SIGNALS ──────────────────────────────────────────────
    st.markdown("**📈 Exit Readiness (Step 6)**")
    with st.container():
        enrichment_toggles["sell_signals"] = st.checkbox(
            "🎯 Sell Signals",
            value=True,
            help="M&A readiness: director churn, late filings, ownership",
            key="enrichment_sell_signals"
        )
        if enrichment_toggles["sell_signals"]:
            st.caption("✓ Exit Score A-D • Director Churn • Late Filings")

    st.divider()

    # ── 7-9. OPERATIONAL ─────────────────────────────────────────────
    st.markdown("**🔧 Operational Intelligence (Step 7-9)**")
    with st.container():
        enrichment_toggles["contracts"] = st.checkbox(
            "📜 Government Contracts",
            value=False,
            help="UK gov procurement, tenders, contracts finder",
            key="enrichment_contracts"
        )
        if enrichment_toggles["contracts"]:
            st.caption("✓ Active Contracts • Bid History • Spend")

        enrichment_toggles["digital"] = st.checkbox(
            "🌐 Digital Health",
            value=False,
            help="Website age, tech stack, social presence",
            key="enrichment_digital"
        )
        if enrichment_toggles["digital"]:
            st.caption("✓ Domain Age • Tech Stack • LinkedIn • Job Postings")

        enrichment_toggles["accreditations"] = st.checkbox(
            "✅ Accreditations",
            value=False,
            help="ISO certs, industry standards, safety registers",
            key="enrichment_accreditations"
        )
        if enrichment_toggles["accreditations"]:
            st.caption("✓ ISO 9001 • Safety • CQC • Environmental")

    st.divider()

    # ── 11-12. STRATEGIC ─────────────────────────────────────────────
    st.markdown("**🎯 Strategic Analysis (Step 11-12)**")
    with st.container():
        enrichment_toggles["competitor_map"] = st.checkbox(
            "🗺️ Competitor Mapping",
            value=False,
            help="Geographic & operational competitors, roll-up opportunities",
            key="enrichment_competitor_map"
        )
        if enrichment_toggles["competitor_map"]:
            st.caption("✓ Top 10 Competitors • Market Concentration • Fragmentation")

        enrichment_toggles["acquisition_score"] = st.checkbox(
            "⭐ Acquisition Score",
            value=True,
            help="M&A attractiveness: fragmentation, recurring, ops improvement",
            key="enrichment_acquisition_score"
        )
        if enrichment_toggles["acquisition_score"]:
            st.caption("✓ Score 0-100 • Fragmentation • Bolt-on Fit • Exit Appeal")

# ============================================================================
# MAIN: SEARCH & PROGRESS
# ============================================================================

st.title("💬 Smart Search")
st.markdown("Describe what companies you're looking for, configure enrichment options, and launch your batch search.")

# Status indicators
col1, col2, col3 = st.columns(3)
with col1:
    status = "🚀 Ready to Search" if not st.session_state.processing else "⏳ Processing..."
    st.metric("Status", status)
with col2:
    st.metric("Plan", "Standard (2GB)")
with col3:
    st.metric("Batch Size", "750 companies")

# ============================================================================
# MAIN SEARCH BUTTON
# ============================================================================

def build_command_args(search_query, max_companies, enrichment_toggles):
    """Build command-line arguments for run.py based on user selections."""
    args = ["python", "run.py"]

    # Add search query
    args.extend(["--sector", search_query])

    # Add max companies
    args.extend(["--max-companies", str(max_companies)])

    # Add enrichment flags (add --no-XXX for disabled options)
    if not enrichment_toggles["accounts_ocr"]:
        args.append("--no-accounts-ocr")
    if not enrichment_toggles["contacts"]:
        args.append("--skip-contacts")
    if not enrichment_toggles["sell_signals"]:
        args.append("--no-sell-signals")
    if not enrichment_toggles["contracts"]:
        args.append("--no-contracts")
    if not enrichment_toggles["digital"]:
        args.append("--no-digital")
    if not enrichment_toggles["accreditations"]:
        args.append("--no-accreditations")
    if not enrichment_toggles.get("employee_data", False):
        args.append("--no-employee-data")
    if not enrichment_toggles["competitor_map"]:
        args.append("--no-competitor-map")
    if not enrichment_toggles["acquisition_score"]:
        args.append("--no-acquisition-score")

    return args


if st.button("🚀 Launch Search", use_container_width=True, key="search_btn", disabled=st.session_state.processing):
    if not search_query.strip():
        st.error("❌ Please enter a search query")
    else:
        st.session_state.processing = True
        st.rerun()


# ============================================================================
# PROCESSING DISPLAY
# ============================================================================

if st.session_state.processing:
    st.markdown("---")
    st.subheader("🔄 Processing Progress")

    # Show configuration summary
    selected_enrichments = [k.replace("_", " ").title() for k, v in enrichment_toggles.items() if v]
    st.info(f"""
    **Search:** {search_query}
    **Max Companies:** {max_companies:,}
    **Enrichments:** {', '.join(selected_enrichments) if selected_enrichments else 'Core only'}
    """)

    # Create progress containers
    progress_container = st.container()
    log_container = st.container()

    with progress_container:
        progress_bar = st.progress(0)
        status_text = st.empty()

    # Build and execute command
    cmd_args = build_command_args(search_query, max_companies, enrichment_toggles)

    try:
        # Run pipeline with streaming output
        with st.spinner("🔄 Executing pipeline..."):
            process = subprocess.Popen(
                cmd_args,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1
            )

            output_lines = []
            batch_count = 0
            estimated_batches = (max_companies + 749) // 750  # 750 companies per batch

            for line in process.stdout:
                line = line.strip()
                if line:
                    output_lines.append(line)
                    st.session_state.process_log.append(line)

                    # Track batch completion
                    if "BATCH" in line and "of" in line:
                        # Extract batch number from "BATCH X/Y"
                        parts = line.split("/")
                        if len(parts) == 2:
                            try:
                                batch_num = int(parts[0].split()[-1])
                                total = int(parts[1].split()[0])
                                progress_value = batch_num / total
                                progress_bar.progress(min(progress_value, 0.99))
                                status_text.write(f"Processing Batch {batch_num}/{total}...")
                            except (ValueError, IndexError):
                                pass

                    # Show output in log
                    if len(output_lines) <= 50:
                        with log_container:
                            if "BATCH" in line:
                                st.write(f"**{line}**")
                            else:
                                st.write(line)

            process.wait()

            if process.returncode == 0:
                progress_bar.progress(1.0)
                status_text.write("✅ Pipeline completed successfully!")

                # Display API key performance stats
                with st.expander("📊 API Key Performance Stats"):
                    st.text(format_stats())

                # Locate output files
                output_dir = Path("output")
                if output_dir.exists():
                    # Find Excel files
                    excel_files = list(output_dir.glob("*.xlsx"))
                    if excel_files:
                        # Most recent file is the combined result
                        combined_file = max(excel_files, key=lambda p: p.stat().st_mtime)
                        st.session_state.combined_file = str(combined_file)

                        # Split into batch files (750 per batch)
                        try:
                            # Read Excel: skiprows=2 skips title and subtitle (rows 0-1)
                            # This makes row 3 (0-indexed as row 2 before skip) become the header
                            df = pd.read_excel(combined_file, sheet_name="PE Pipeline", skiprows=2, header=0)
                            # Remove any rows with all NaN (safeguard)
                            df = df.dropna(how='all')
                            batch_size = 750
                            num_batches = (len(df) + batch_size - 1) // batch_size

                            # Create batch CSVs
                            batch_dir = output_dir / "batch_files"
                            batch_dir.mkdir(exist_ok=True)

                            for batch_num in range(1, num_batches + 1):
                                start_idx = (batch_num - 1) * batch_size
                                end_idx = min(batch_num * batch_size, len(df))
                                batch_df = df.iloc[start_idx:end_idx]

                                batch_file = batch_dir / f"batch_{batch_num:03d}.csv"
                                batch_df.to_csv(batch_file, index=False)
                                st.session_state.batch_files[str(batch_num)] = str(batch_file)

                            status_text.write(f"✅ Split into {num_batches} batches for download")
                        except Exception as e:
                            st.warning(f"Could not split into batches: {e}")

                # Save search to active_searches for persistence
                search_id = datetime.now().strftime("%Y%m%d_%H%M%S")
                st.session_state.active_searches[search_id] = {
                    "query": search_query,
                    "status": "✅ Complete",
                    "progress": 100,
                    "combined_file": st.session_state.combined_file,
                    "batch_files": st.session_state.batch_files,
                    "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                }

                # Persist to disk so searches survive page refresh
                save_searches_to_disk(st.session_state.active_searches)
                print(f"✅ Saved search history ({len(st.session_state.active_searches)} total searches)")

                # Send completion email with database-backed retry system
                # Primary: Send immediately from Streamlit
                # Backup: Database-backed queue for background worker if direct send fails
                try:
                    excel_file = st.session_state.combined_file or ""
                    summary = {
                        'total': st.session_state.total_found or 0,
                        'tier1': 0,
                        'tier2': 0,
                        'family': 0,
                        'directors': 0
                    }
                    sector = search_query[:50]

                    # 1. Save to database (for background worker as safety net)
                    print("💾 Saving completion to database...")
                    completion_id = save_completion(
                        excel_path=excel_file,
                        sector=sector,
                        summary=summary,
                        batch_files=st.session_state.batch_files
                    )

                    # 2. Send email immediately
                    print("📧 Sending completion email...")
                    email_sent = send_completion_email(
                        excel_path=excel_file,
                        sector=sector,
                        summary=summary,
                        batch_files=st.session_state.batch_files
                    )

                    if email_sent and completion_id:
                        print("✅ Email sent successfully!")
                        mark_email_sent(completion_id)
                        st.success("✅ Completion email sent!")
                    elif completion_id:
                        print("⚠️  Email send failed, but database backup is ready for worker")
                        st.warning("Search complete! Email failed, but background worker will retry")
                    else:
                        print("⚠️  Failed to save completion to database")
                        st.warning("Search complete but notification system issue - manual email may be needed")

                except Exception as e:
                    print(f"⚠️  Error during completion notification: {e}")
                    st.warning(f"Search complete but notification failed: {e}")

                st.session_state.processing = False
                st.rerun()
            else:
                stderr = process.stderr.read() if process.stderr else "Unknown error"
                st.error(f"❌ Pipeline failed:\n{stderr}")
                st.session_state.processing = False

    except Exception as e:
        st.error(f"❌ Error executing pipeline: {str(e)}")
        st.session_state.processing = False

# ============================================================================
# BATCH DOWNLOADS (if completed)
# ============================================================================

st.markdown("---")

# Tabs for In Progress Searches, Individual Batches, and Combined Download
tab1, tab2, tab3 = st.tabs(["⏳ In Progress Searches", "📥 Individual Batches", "📦 Combined Download"])

with tab1:
    st.subheader("Active Searches")
    if st.session_state.active_searches:
        st.info(f"📂 Loaded {len(st.session_state.active_searches)} search(es) from history")
        for search_id, search_data in st.session_state.active_searches.items():
            col1, col2, col3, col4 = st.columns([2, 1, 1, 1])
            with col1:
                st.write(f"**Query:** {search_data['query'][:50]}...")
            with col2:
                st.write(f"**Status:** {search_data['status']}")
            with col3:
                if 'progress' in search_data:
                    st.write(f"**Progress:** {search_data['progress']}%")
            with col4:
                if search_data['status'] == '✅ Complete':
                    if 'combined_file' in search_data and search_data['combined_file']:
                        combined_file_path = search_data['combined_file']
                        if Path(combined_file_path).exists():
                            with open(combined_file_path, "rb") as f:
                                st.download_button(
                                    label="📥",
                                    data=f.read(),
                                    file_name=f"search_{search_id}_results.xlsx",
                                    key=f"download_active_{search_id}"
                                )
                        else:
                            st.caption("⚠️ File not found")
                    else:
                        st.caption("📁 Processing...")
    else:
        st.info("No active searches. Start a new search using 'New Search' tab or Launch Search button.")

with tab2:
    st.subheader("Individual Batch Downloads")

    # Restore batch_files from persisted searches if empty and there are completed searches
    if not st.session_state.batch_files and st.session_state.active_searches:
        # Get the most recent completed search
        completed_searches = [
            (sid, sdata) for sid, sdata in st.session_state.active_searches.items()
            if sdata.get('status') == '✅ Complete'
        ]
        if completed_searches:
            # Sort by search_id (which is timestamp) and get the most recent
            most_recent_id, most_recent_data = sorted(completed_searches, key=lambda x: x[0])[-1]
            if 'batch_files' in most_recent_data:
                st.session_state.batch_files = most_recent_data['batch_files']

    if st.session_state.batch_files:
        for batch_num in sorted(st.session_state.batch_files.keys(), key=lambda x: int(x) if x.isdigit() else 0):
            batch_path = st.session_state.batch_files[batch_num]
            if Path(batch_path).exists():
                with open(batch_path, "rb") as f:
                    batch_data = f.read()

                col1, col2, col3 = st.columns([1, 2, 1])
                with col1:
                    st.write(f"**Batch {batch_num}**")
                with col2:
                    # Read CSV to show company count
                    try:
                        df = pd.read_csv(batch_path)
                        st.write(f"✅ Complete ({len(df)} companies)")
                    except:
                        st.write("✅ Complete")
                with col3:
                    st.download_button(
                        label="📥",
                        data=batch_data,
                        file_name=f"batch_{int(batch_num):03d}.csv",
                        key=f"batch_download_{batch_num}",
                        use_container_width=True
                    )
    else:
        st.info("No individual batch files available. Combined download below.")

with tab3:
    st.subheader("Combined Results Download")

    # Restore combined_file from persisted searches if empty and there are completed searches
    if not st.session_state.combined_file and st.session_state.active_searches:
        # Get the most recent completed search
        completed_searches = [
            (sid, sdata) for sid, sdata in st.session_state.active_searches.items()
            if sdata.get('status') == '✅ Complete' and sdata.get('combined_file')
        ]
        if completed_searches:
            # Sort by search_id (which is timestamp) and get the most recent
            most_recent_id, most_recent_data = sorted(completed_searches, key=lambda x: x[0])[-1]
            if 'combined_file' in most_recent_data:
                st.session_state.combined_file = most_recent_data['combined_file']

    if st.session_state.combined_file and Path(st.session_state.combined_file).exists():
        with open(st.session_state.combined_file, "rb") as f:
            combined_data = f.read()

        # Get file info
        file_path = Path(st.session_state.combined_file)
        file_size_mb = file_path.stat().st_size / (1024 * 1024)

        st.success(f"✅ Combined file ready ({file_size_mb:.1f} MB)")
        st.download_button(
            label="📥 Download All Results (Combined Excel)",
            data=combined_data,
            file_name=f"companies_combined_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx",
            key="combined_download",
            use_container_width=True
        )
    else:
        st.info("Combined file is being processed...")

# ============================================================================
# REFERENCE: ENRICHMENT OPTIONS
# ============================================================================

st.markdown("---")
with st.expander("ℹ️ Enrichment Options Reference"):
    st.markdown("""
    | Step | Option | What It Does | Time | Default |
    |------|--------|-------------|------|---------|
    | 4b | Accounts OCR | Extract P&L from filed PDFs using OCR | +15min | ✅ |
    | 4c | Employee Data | Extract FTE count from filed accounts | +3min | ❌ |
    | 5 | Contacts | Directors, officers, employees | +5min | ✅ |
    | 6 | Sell Signals | Identify M&A targets, acquisition flags | +3min | ✅ |
    | 7 | Contracts | Government contracts & procurement | +5min | ❌ |
    | 8 | Digital Health | Website, tech stack, digital presence | +2min | ❌ |
    | 9 | Accreditations | ISO, industry certifications | +3min | ❌ |
    | 11 | Competitor Map | Competitive positioning analysis | +3min | ❌ |
    | 12 | Acquisition Score | M&A attractiveness rating (1-100) | +2min | ✅ |

    **Base processing time:** ~45 minutes per 750 companies

    **Impact of disabling steps:**
    - Each step you disable saves 2-15 minutes per batch
    - Unchecked columns still appear in Excel with "not selected" value
    - Toggle options between searches as needed

    **Employee Data (FTE) includes:**
    - Employee count from filed accounts
    - Full-Time Equivalent (FTE) calculations
    - Staff cost ratio analysis
    - Headcount trends
    """)
