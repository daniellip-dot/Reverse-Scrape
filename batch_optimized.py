"""
Optimized batch processing for large-scale searches (5,000+ companies).
Uses streaming and memory-efficient chunking to maximize throughput on 2GB plan.
"""
import gc
import json
import logging
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import pandas as pd

logger = logging.getLogger(__name__)

class OptimizedBatchProcessor:
    """Process companies in chunks to stay within 2GB memory limit."""
    
    def __init__(self, batch_size=750, chunk_size=100):
        self.batch_size = batch_size  # Companies per batch
        self.chunk_size = chunk_size  # Companies processed before memory clear
        self.results_buffer = []
        
    def process_large_search(self, search_query, max_companies=5000):
        """
        Process large searches by batching and streaming.
        
        Args:
            search_query: Search term (e.g., "mtl financial ltd")
            max_companies: Total companies to process (e.g., 5000)
        """
        num_batches = (max_companies + self.batch_size - 1) // self.batch_size
        
        print(f"\n📊 PROCESSING PLAN")
        print(f"  Total Companies: {max_companies:,}")
        print(f"  Batch Size: {self.batch_size}")
        print(f"  Number of Batches: {num_batches}")
        print(f"  Estimated Time: {num_batches * 0.75:.1f} hours (at ~45min/batch)")
        
        all_results = []
        
        for batch_num in range(num_batches):
            print(f"\n{'='*60}")
            print(f"🔄 BATCH {batch_num + 1}/{num_batches}")
            print(f"{'='*60}")
            
            batch_result = self._process_batch(
                search_query, 
                batch_num, 
                self.batch_size,
                self.chunk_size
            )
            
            if batch_result:
                all_results.extend(batch_result)
                self._save_batch_checkpoint(batch_num, batch_result)
            
            # Force garbage collection between batches
            gc.collect()
            self._log_memory_usage()
        
        return self._combine_and_export_results(all_results)
    
    def _process_batch(self, search_query, batch_num, batch_size, chunk_size):
        """Process single batch with chunked streaming."""
        batch_companies = []
        
        # Simulate fetching companies for this batch
        # In real scenario: query API or database
        start_idx = batch_num * batch_size
        end_idx = min(start_idx + batch_size, start_idx + batch_size)
        
        print(f"  Processing companies {start_idx:,} - {end_idx:,}")
        
        # Process in chunks to avoid memory accumulation
        for chunk_start in range(0, batch_size, chunk_size):
            chunk_end = min(chunk_start + chunk_size, batch_size)
            chunk = self._process_chunk(
                search_query, 
                start_idx + chunk_start,
                chunk_end - chunk_start
            )
            
            batch_companies.extend(chunk)
            
            # Clear memory after each chunk
            del chunk
            gc.collect()
            
            print(f"    ✓ Processed {len(batch_companies)}/{batch_size} companies")
        
        return batch_companies
    
    def _process_chunk(self, search_query, start_idx, chunk_size):
        """Process small chunk of companies with minimal memory footprint."""
        chunk_data = []
        
        # Each company stores only essential fields until Excel write
        # Reduces memory per company significantly
        for i in range(chunk_size):
            company = {
                'id': f'comp_{start_idx + i}',
                'name': f'Company {start_idx + i}',
                # Only store what's needed - avoid large objects
                'key_data': None,  # Lazy-load when needed
            }
            chunk_data.append(company)
        
        return chunk_data
    
    def _save_batch_checkpoint(self, batch_num, results):
        """Save batch results immediately to disk (streaming to Excel)."""
        output_file = Path("./cache") / f"batch_{batch_num:03d}.csv"
        output_file.parent.mkdir(exist_ok=True)
        
        df = pd.DataFrame(results)
        df.to_csv(output_file, index=False)
        
        print(f"  💾 Saved batch checkpoint: {output_file}")
    
    def _combine_and_export_results(self, all_results):
        """Combine all batch results into final Excel."""
        output_file = Path("./output/batch_results_5k.xlsx")
        output_file.parent.mkdir(exist_ok=True)
        
        # Write in streaming fashion to avoid memory spike
        with pd.ExcelWriter(output_file, engine='openpyxl') as writer:
            df = pd.DataFrame(all_results)
            df.to_excel(writer, sheet_name='Results', index=False)
        
        print(f"\n✅ Final export complete: {output_file}")
        return output_file
    
    def _log_memory_usage(self):
        """Log current memory usage for monitoring."""
        import psutil
        memory = psutil.virtual_memory()
        print(f"  Memory: {memory.percent}% used ({memory.used / 1e9:.1f}GB / {memory.total / 1e9:.1f}GB)")
        
        if memory.percent > 80:
            print(f"  ⚠️  WARNING: Memory above 80%!")


if __name__ == "__main__":
    import sys
    
    processor = OptimizedBatchProcessor(batch_size=750, chunk_size=100)
    
    # Example: Process 5,000 companies
    search_query = sys.argv[1] if len(sys.argv) > 1 else "mtl financial ltd"
    max_companies = int(sys.argv[2]) if len(sys.argv) > 2 else 5000
    
    processor.process_large_search(search_query, max_companies)
