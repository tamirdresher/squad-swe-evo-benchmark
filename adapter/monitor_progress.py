#!/usr/bin/env python3
"""
Monitor SWE-EVO benchmark progress
"""

import json
import os
import time
from datetime import datetime
from pathlib import Path

def check_progress():
    """Check progress of the full benchmark run"""
    preds_file = Path("results/squad-default/preds.json")
    
    if not preds_file.exists():
        print("[ERROR] No results file found yet")
        print(f"   Expected: {preds_file.absolute()}")
        return
    
    # Load predictions
    with open(preds_file) as f:
        preds = json.load(f)
    
    total_instances = 48
    completed = len(preds)
    remaining = total_instances - completed
    percent = (completed / total_instances) * 100
    
    # Calculate estimated time remaining (assuming 15min average per instance)
    avg_time_per_instance = 15  # minutes
    estimated_remaining_minutes = remaining * avg_time_per_instance
    estimated_remaining_hours = estimated_remaining_minutes / 60
    
    print(f"\n{'='*60}")
    print(f"SWE-EVO Benchmark Progress")
    print(f"{'='*60}")
    print(f"Completed: {completed} / {total_instances} ({percent:.1f}%)")
    print(f"Remaining: {remaining} instances")
    print(f"Estimated time remaining: {estimated_remaining_hours:.1f} hours")
    print(f"\nCompleted instances:")
    for instance_id in sorted(preds.keys()):
        patch_size = len(preds[instance_id]["model_patch"])
        print(f"  [OK] {instance_id} ({patch_size:,} bytes)")
    print(f"{'='*60}\n")
    
    # Check if complete
    if completed == total_instances:
        print("[SUCCESS] All instances complete! Ready for evaluation.")
        print("\nNext step:")
        print("  cd SWE-EVO/SWE-bench")
        print("  python evaluate_instance.py --trajectories_path ../../results/squad-default/preds.json --scaffold SWE-agent --max_workers 4")

if __name__ == "__main__":
    check_progress()
