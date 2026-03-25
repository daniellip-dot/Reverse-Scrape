"""
Memory Profiler - Determine optimal batch size for your 2GB plan.
Run this first to understand actual memory usage patterns.
"""
import psutil
import subprocess
import time
from pathlib import Path

class MemoryProfiler:
    def __init__(self):
        self.results = []
    
    def profile_company_count(self, company_count):
        """Test memory usage for a specific company count."""
        print(f"\n{'='*60}")
        print(f"📊 Profiling: {company_count:,} companies")
        print(f"{'='*60}")
        
        # Get initial memory
        process = psutil.Process()
        mem_before = process.memory_info().rss / 1e9
        
        print(f"Memory before: {mem_before:.2f}GB")
        print("Running search...")
        
        # Run the search
        start_time = time.time()
        try:
            result = subprocess.run(
                ["python", "run.py", 
                 "--search-query", "test", 
                 "--max-companies", str(company_count)],
                capture_output=True,
                timeout=600
            )
            elapsed = time.time() - start_time
        except subprocess.TimeoutExpired:
            elapsed = 600
            print("⚠️  TIMEOUT - Search took > 10 minutes")
        
        # Get final memory
        mem_after = process.memory_info().rss / 1e9
        mem_used = mem_after - mem_before
        system_memory = psutil.virtual_memory()
        
        result_data = {
            'companies': company_count,
            'memory_used': mem_used,
            'memory_before': mem_before,
            'memory_after': mem_after,
            'system_percent': system_memory.percent,
            'time_seconds': elapsed,
        }
        self.results.append(result_data)
        
        print(f"Memory after:  {mem_after:.2f}GB")
        print(f"Memory used:   {mem_used:.2f}GB")
        print(f"System usage:  {system_memory.percent}%")
        print(f"Time elapsed:  {elapsed:.1f} seconds")
        print(f"Rate:          {company_count/elapsed:.1f} companies/sec")
        
        return result_data
    
    def recommend_batch_size(self):
        """Recommend optimal batch size based on profiling."""
        if not self.results:
            print("No results to analyze")
            return
        
        print(f"\n{'='*60}")
        print("📈 ANALYSIS & RECOMMENDATIONS")
        print(f"{'='*60}\n")
        
        # Find max safe batch size
        max_safe_memory = 1.5  # Leave 500MB headroom on 2GB
        
        print("Memory Usage by Company Count:")
        for r in self.results:
            companies = r['companies']
            mem = r['memory_used']
            # Extrapolate to 5000
            extrapolated = mem * (5000 / companies) if companies > 0 else 0
            
            print(f"  {companies:>5,} companies → {mem:.2f}GB used " + 
                  f"(extrapolates to {extrapolated:.2f}GB for 5,000)")
        
        # Recommend batch size
        print("\n💡 BATCH SIZE RECOMMENDATION:")
        
        test_100 = next((r for r in self.results if r['companies'] == 100), None)
        if test_100:
            mem_per_100 = test_100['memory_used']
            safe_batch = int((max_safe_memory / mem_per_100) * 100)
            
            print(f"  Per 100 companies: {mem_per_100:.2f}GB")
            print(f"  Safe batch size: {safe_batch:,} companies")
            print(f"  Recommended batch size: {safe_batch - 50:,} (with 50 company safety margin)")
            print(f"\n  Number of batches for 5,000: {5000 / max(safe_batch - 50, 100):.1f}")
        
        # Time estimate
        if self.results:
            rate = min(r['companies'] / r['time_seconds'] for r in self.results)
            total_time = 5000 / rate
            print(f"\n⏱️  TIME ESTIMATE:")
            print(f"  Current rate: {rate:.1f} companies/second")
            print(f"  Estimated time for 5,000: {total_time/60:.1f} minutes ({total_time/3600:.1f} hours)")
    
    def run_full_profile(self):
        """Run complete memory profiling."""
        print("\n╔════════════════════════════════════════════════════════════╗")
        print("║        MEMORY PROFILING - BATCH SIZE OPTIMIZER            ║")
        print("╚════════════════════════════════════════════════════════════╝")
        
        # Test progressively larger searches
        test_sizes = [50, 100, 200, 500]
        
        for size in test_sizes:
            self.profile_company_count(size)
            time.sleep(2)  # Wait between tests
        
        self.recommend_batch_size()
        
        print(f"\n✨ Profiling complete!")
        print(f"   Use these results to set BATCH_SIZE in batch_config.py")

if __name__ == "__main__":
    import sys
    
    profiler = MemoryProfiler()
    
    if len(sys.argv) > 1:
        # Profile specific size
        size = int(sys.argv[1])
        profiler.profile_company_count(size)
    else:
        # Run full profile
        profiler.run_full_profile()
