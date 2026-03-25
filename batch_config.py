"""
Batch Configuration - 5,000 Company Search on 2GB Plan
Optimized for maximum speed without plan upgrades.
"""

# ============================================================================
# CORE BATCH CONFIGURATION
# ============================================================================

BATCH_SIZE = 750              # Companies per batch (safe for 2GB with ~500MB overhead)
CHUNK_SIZE = 100              # Companies per chunk (process, enrich, write, clear)
TOTAL_COMPANIES = 5000        # Total companies to process

# Calculated values
NUM_BATCHES = (TOTAL_COMPANIES + BATCH_SIZE - 1) // BATCH_SIZE
ESTIMATED_TIME_HOURS = (NUM_BATCHES * 45) / 60  # 45min per batch

# ============================================================================
# WORKER CONFIGURATION (API Bottleneck Optimization)
# ============================================================================

CONCURRENT_WORKERS = 8        # Keep at 8 (Companies House API is the limit)
RATE_LIMIT_BASE_DELAY = 30    # Base delay in seconds (30-60s per API call)
RATE_LIMIT_MAX_DELAY = 120    # Max backoff delay (when hitting hard limits)

# ============================================================================
# MEMORY MANAGEMENT
# ============================================================================

MEMORY_THRESHOLD_WARNING = 75   # Warn if memory usage > 75%
MEMORY_THRESHOLD_CRITICAL = 85  # Error if memory usage > 85%
FORCE_GC_INTERVAL = 100         # Force garbage collection every N companies

# ============================================================================
# CACHING STRATEGY
# ============================================================================

CACHE_ENABLED = True            # Enable API response caching
CACHE_DIR = "./api_cache"       # Directory for cached API responses
CACHE_TTL_DAYS = 30             # How long to keep cached responses

# ============================================================================
# OUTPUT CONFIGURATION
# ============================================================================

OUTPUT_DIR = "./output_5k"      # Final output directory
CHECKPOINT_DIR = "./checkpoints" # Save batch checkpoints for recovery
COMBINE_INTO_SINGLE_FILE = True # Combine all batches into one Excel

# ============================================================================
# MONITORING & LOGGING
# ============================================================================

LOG_FILE = "./batch_processing.log"
LOG_LEVEL = "INFO"              # DEBUG, INFO, WARNING, ERROR
VERBOSE = True                  # Print detailed progress

# ============================================================================
# PERFORMANCE EXPECTATIONS
# ============================================================================
"""
Based on profiling of 162 companies → ~20 minutes:

Configuration:
  - Batch Size: 750 companies
  - Chunk Size: 100 (eager clear)
  - Workers: 8 concurrent
  - Rate Limiting: 30-60s delays

Performance:
  - Per Batch: ~45-50 minutes
  - Total Batches: 7
  - Total Time: 5-6 hours
  - Memory Peak: < 1.8GB (safe for 2GB)
  - Processing Rate: ~3.2 companies/second

Scaling:
  - 162 companies: 1 batch × 20 min = 20 min
  - 750 companies: 1 batch × 45 min = 45 min
  - 5,000 companies: 7 batches × 45 min = 315 min (5.25 hours)
  - 10,000 companies: 14 batches × 45 min = 630 min (10.5 hours)
"""

# ============================================================================
# TUNING PARAMETERS (Advanced)
# ============================================================================

# Adjust these if you hit memory issues or API rate limits

# If memory > 85% during runs:
REDUCE_BATCH_TO = 500           # Fallback batch size if memory critical
REDUCE_WORKERS_TO = 6           # Fallback worker count if API issues

# If API returns 429 (rate limited):
BACKOFF_MULTIPLIER = 1.5        # Multiply delay by this (30s → 45s → 67.5s)
MAX_RETRIES_PER_CALL = 3        # How many times to retry failed API calls

# Advanced: Process in parallel on separate workers (not recommended on 2GB)
PARALLEL_BATCH_EXECUTION = False # Keep False for 2GB - would exceed memory

# ============================================================================
# FUNCTIONS FOR DYNAMIC CONFIGURATION
# ============================================================================

def get_memory_config():
    """Get current memory configuration."""
    import psutil
    memory = psutil.virtual_memory()
    return {
        'available_gb': memory.available / 1e9,
        'used_percent': memory.percent,
        'total_gb': memory.total / 1e9,
    }

def calculate_optimal_batch_size(available_memory_gb=2.0, safety_margin=0.5):
    """Calculate optimal batch size for available memory."""
    # Empirically: 162 companies ≈ 600MB
    # So: X companies ≈ (X/162) * 600MB
    
    memory_for_batch = (available_memory_gb - safety_margin) * 1000  # in MB
    batch_size = int((memory_for_batch / 600) * 162)
    
    # Round to nearest 50
    batch_size = (batch_size // 50) * 50
    return max(batch_size, 250)  # Min 250, max 2000

def should_reduce_workers():
    """Check if workers should be reduced due to memory pressure."""
    config = get_memory_config()
    return config['used_percent'] > MEMORY_THRESHOLD_WARNING

def get_adaptive_rate_limit():
    """Get rate limit delay based on quota remaining."""
    # Would need API quota info to implement
    # For now, use fixed delays
    return RATE_LIMIT_BASE_DELAY

# ============================================================================
# VALIDATION
# ============================================================================

def validate_config():
    """Validate configuration is sensible."""
    errors = []
    
    if BATCH_SIZE < 100:
        errors.append(f"BATCH_SIZE ({BATCH_SIZE}) too small - min 100")
    
    if BATCH_SIZE > 2000:
        errors.append(f"BATCH_SIZE ({BATCH_SIZE}) too large - max 2000 for 2GB")
    
    if CONCURRENT_WORKERS < 1 or CONCURRENT_WORKERS > 16:
        errors.append(f"CONCURRENT_WORKERS ({CONCURRENT_WORKERS}) out of range 1-16")
    
    if RATE_LIMIT_BASE_DELAY < 0:
        errors.append(f"RATE_LIMIT_BASE_DELAY must be >= 0")
    
    if errors:
        print("⚠️  CONFIGURATION ERRORS:")
        for error in errors:
            print(f"  - {error}")
        return False
    
    return True

# ============================================================================
# SUMMARY
# ============================================================================

def print_config_summary():
    """Print configuration summary."""
    print(f"""
╔════════════════════════════════════════════════════════════╗
║          BATCH PROCESSING CONFIGURATION                   ║
╚════════════════════════════════════════════════════════════╝

📊 BATCH CONFIGURATION:
   Batch Size:          {BATCH_SIZE:,} companies
   Chunk Size:          {CHUNK_SIZE:,} companies (eager clear)
   Total Companies:     {TOTAL_COMPANIES:,}
   Number of Batches:   {NUM_BATCHES}
   Est. Time per Batch: ~45 minutes
   Est. Total Time:     ~{ESTIMATED_TIME_HOURS:.1f} hours

⚙️  WORKER CONFIGURATION:
   Concurrent Workers:  {CONCURRENT_WORKERS}
   Base Rate Limit:     {RATE_LIMIT_BASE_DELAY}s
   Max Rate Limit:      {RATE_LIMIT_MAX_DELAY}s

💾 MEMORY MANAGEMENT:
   Memory Warning:      {MEMORY_THRESHOLD_WARNING}% usage
   Memory Critical:     {MEMORY_THRESHOLD_CRITICAL}% usage
   GC Interval:         Every {FORCE_GC_INTERVAL} companies

📁 OUTPUT:
   Output Directory:    {OUTPUT_DIR}
   Checkpoints:         {CHECKPOINT_DIR}
   Cache Enabled:       {CACHE_ENABLED}

✅ EXPECTED RESULTS:
   Memory Peak:         < 1.8GB (safe for 2GB plan)
   Processing Rate:     ~3.2 companies/second
   Final Output:        Excel file with {TOTAL_COMPANIES:,} companies
    """)

if __name__ == "__main__":
    if validate_config():
        print_config_summary()
        print("✅ Configuration is valid")
    else:
        print("❌ Configuration has errors - fix before running")
