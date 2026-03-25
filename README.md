# PE Deal Sourcing Pipeline

A comprehensive UK company data enrichment pipeline for Private Equity deal sourcing.

## Features

- **Sector Discovery**: SIC code-based or keyword search via Companies House API
- **Manual Lookups**: Direct company number or name searches
- **10+ Enrichment Modules**: Financials, directors, PSCs, digital health, sell signals, contracts, competitors, etc.
- **Accounts OCR**: Extract actual P&L from filed PDF accounts using Tesseract
- **Excel Output**: Comprehensive multi-sheet Excel with all enriched data
- **Streamlit Dashboard**: Interactive results viewer and re-enrichment tool
- **Rate Limit Resilience**: Unlimited exponential backoff retry on 429 rate limits

## Setup

1. **API Keys**: Add to GitHub secrets or `.ch_api_key` file:
   - `CH_API_KEY` (Companies House, up to 5 keys)
   - `DISIFY_API_KEY` (email verification, optional)
   - Other service keys as needed

2. **Data**: Download bulk Companies House datasets:
   - Extract to `datasets/uk_companies_full/BasicCompanyData-*.zip` (7 parts)

3. **Local DB** (optional, for fast sector discovery):
   ```bash
   python3 build_local_db.py
   ```

## Usage

### Command Line
```bash
# Sector search
python3 run.py --sector "roofing companies in the uk"

# Manual company list
python3 run.py --companies "ACME LTD|07827663|SC371215"

# Excel output only (from existing enriched_companies.json)
python3 run.py --excel-only

# Run batch enrichment on a slice
python3 run.py --batch-enrich --batch 1 --batch-count 8
```

### GitHub Actions

Trigger "PE Deal Sourcing — Sector Search" workflow with:
- **sector**: description (e.g. "fire safety")
- **companies**: pipe-separated names/numbers (optional)
- **module toggles**: enable/disable enrichment modules

## Architecture

- **Step 1 (Discover)**: Search via SIC codes or API, financials enrichment
- **Step 2 (Enrich ×8)**: Parallel enrichment batches (directors, PSCs, digital, signals, etc)
- **Step 3 (Merge & Excel)**: Merge batch results, build comprehensive Excel

## Key Files

- `run.py` - Main pipeline orchestrator
- `build_excel.py` - Excel output builder (12+ sheets)
- `streamlit_app.py` - Interactive dashboard
- `ch_financials.py` - Companies House financials + filing history
- `ch_accounts_ocr.py` - PDF OCR for actual P&L
- `ch_contacts.py` - Director contact inference
- `sell_signals.py` - Exit readiness signals
- `sic_discovery.py` - SIC code discovery engine
- `concurrent_pipeline.py` - Rate limiter and batch orchestration

## Workflows

- **PE Deal Sourcing**: Main pipeline (discover → enrich → merge)
- **Auto-retry**: Retries failed batches automatically
- **Estimate**: Quick preview (SIC validation only)
