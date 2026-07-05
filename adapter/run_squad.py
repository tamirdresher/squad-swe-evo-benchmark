#!/usr/bin/env python3
"""
Squad adapter for SWE-EVO benchmark

This adapter feeds SWE-EVO instances to Squad and captures the resulting patches
in SWE-agent format for evaluation.

Usage:
    python run_squad.py --instances <instance-id> [--output-dir <dir>]
    python run_squad.py --instances all --output-dir results/squad-default
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from datetime import datetime

def parse_args():
    parser = argparse.ArgumentParser(description="Run Squad on SWE-EVO instances")
    parser.add_argument("--instances", required=True, help="Instance ID or 'all'")
    parser.add_argument("--output-dir", default="results/squad-run", help="Output directory")
    parser.add_argument("--dry-run", action="store_true", help="Print prompts without running")
    parser.add_argument("--max-instances", type=int, help="Limit number of instances (for testing)")
    return parser.parse_args()

def load_instances(instance_filter=None, max_instances=None):
    """Load instances from output_final/*.json"""
    instances_dir = Path("SWE-EVO/output_final")
    instances = []
    
    if instance_filter and instance_filter != "all":
        # Single instance
        instance_file = instances_dir / f"{instance_filter}.json"
        if not instance_file.exists():
            raise FileNotFoundError(f"Instance {instance_filter} not found at {instance_file}")
        with open(instance_file) as f:
            instances.append(json.load(f))
    else:
        # All instances
        for json_file in sorted(instances_dir.glob("*.json")):
            with open(json_file) as f:
                instances.append(json.load(f))
            if max_instances and len(instances) >= max_instances:
                break
    
    return instances

def construct_squad_prompt(instance):
    """Construct the prompt for Squad given a SWE-EVO instance"""
    
    srs = instance["problem_statement"]
    repo = instance["repo"]
    base_commit = instance["base_commit"]
    fail_to_pass = instance.get("FAIL_TO_PASS", [])
    
    prompt = f"""# SWE-EVO Task: {instance["instance_id"]}

## Repository: {repo}
Base commit: `{base_commit}`

## Software Requirements Specification (SRS)

The following changes need to be implemented in this codebase:

{srs}

## Your Task

Implement ALL the changes described in the SRS above. This is a brownfield codebase evolution task — you need to:

1. Understand the existing codebase structure
2. Implement all the features/fixes mentioned in the SRS
3. Ensure the implementation is complete and correct
4. Make sure your changes pass the test suite

## Testing

The following tests should pass after your implementation:
{chr(10).join(f'- {test}' for test in fail_to_pass[:10])}
{f'... and {len(fail_to_pass) - 10} more tests' if len(fail_to_pass) > 10 else ''}

## Output

Produce a complete, working implementation of all changes in the SRS.
Commit your changes with a clear commit message.
"""
    
    return prompt

def run_squad_on_instance(instance, output_dir, dry_run=False):
    """Run Squad on a single instance and capture the resulting patch"""
    
    instance_id = instance["instance_id"]
    repo = instance["repo"]
    base_commit = instance["base_commit"]
    
    print(f"\n{'='*80}")
    print(f"Running Squad on: {instance_id}")
    print(f"Repo: {repo}, Base: {base_commit[:8]}")
    print(f"{'='*80}\n")
    
    # Construct prompt
    prompt = construct_squad_prompt(instance)
    
    if dry_run:
        print("=== PROMPT (dry-run) ===")
        print(prompt)
        return {"instance_id": instance_id, "model_patch": "DRY_RUN"}
    
    # Create temp directory for this instance
    temp_dir = Path(tempfile.mkdtemp(prefix=f"squad_swe_evo_{instance_id.replace('/', '_')}_"))
    repo_dir = temp_dir / "repo"
    prompt_file = temp_dir / "prompt.txt"
    
    try:
        # Write prompt to file
        prompt_file.write_text(prompt, encoding='utf-8')
        
        # 1. Clone the repo
        print(f"Cloning {repo}...")
        repo_url = f"https://github.com/{repo}.git"
        clone_result = subprocess.run(
            ["git", "clone", "--depth", "1", "--no-single-branch", repo_url, str(repo_dir)],
            capture_output=True,
            text=True,
            timeout=300
        )
        if clone_result.returncode != 0:
            raise Exception(f"Clone failed: {clone_result.stderr}")
        
        # 2. Fetch the specific commit if needed
        print(f"Fetching commit {base_commit[:8]}...")
        fetch_result = subprocess.run(
            ["git", "fetch", "origin", base_commit],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=60
        )
        
        # 3. Checkout the base commit
        print(f"Checking out {base_commit[:8]}...")
        checkout_result = subprocess.run(
            ["git", "checkout", base_commit],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=60
        )
        if checkout_result.returncode != 0:
            raise Exception(f"Checkout failed: {checkout_result.stderr}")
        
        # 4. Run Copilot CLI with the prompt
        print(f"Running Copilot (timeout: 60 minutes)...")
        copilot_cmd = [
            "copilot",
            "--yolo",
            "-p", str(prompt_file)
        ]
        
        copilot_result = subprocess.run(
            copilot_cmd,
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=3600  # 60 minutes
        )
        
        print(f"Squad completed with exit code: {copilot_result.returncode}")
        if copilot_result.stdout:
            print(f"Squad stdout (first 500 chars): {copilot_result.stdout[:500]}")
        if copilot_result.stderr:
            print(f"Squad stderr (first 500 chars): {copilot_result.stderr[:500]}")
        
        # 5. Capture git diff as the patch (diff against base commit)
        print(f"Capturing git diff against base commit...")
        diff_result = subprocess.run(
            ["git", "diff", base_commit],
            cwd=repo_dir,
            capture_output=True,
            text=True,
            timeout=60
        )
        
        patch = diff_result.stdout
        
        if not patch.strip():
            print("WARNING: No changes detected in git diff against base commit")
            # Try other approaches
            # Check if there are committed changes
            log_result = subprocess.run(
                ["git", "log", "--oneline", f"{base_commit}..HEAD"],
                cwd=repo_dir,
                capture_output=True,
                text=True,
                timeout=60
            )
            if log_result.stdout.strip():
                print(f"Found commits: {log_result.stdout.strip()}")
                # Get diff of all commits since base
                diff_result = subprocess.run(
                    ["git", "diff", f"{base_commit}..HEAD"],
                    cwd=repo_dir,
                    capture_output=True,
                    text=True,
                    timeout=60
                )
                patch = diff_result.stdout
        
        print(f"Captured patch: {len(patch)} bytes")
        
        return {
            "instance_id": instance_id,
            "model_patch": patch
        }
    
    except subprocess.TimeoutExpired as e:
        print(f"TIMEOUT running Squad on {instance_id}: {e}")
        return {
            "instance_id": instance_id,
            "model_patch": "",
            "error": f"timeout: {e}"
        }
    except Exception as e:
        print(f"ERROR running Squad on {instance_id}: {e}")
        import traceback
        traceback.print_exc()
        return {
            "instance_id": instance_id,
            "model_patch": "",
            "error": str(e)
        }
    finally:
        # Clean up temp directory
        try:
            import shutil
            shutil.rmtree(temp_dir, ignore_errors=True)
            print(f"Cleaned up temp directory: {temp_dir}")
        except Exception as e:
            print(f"Warning: Failed to clean up {temp_dir}: {e}")

def main():
    args = parse_args()
    
    # Create output directory
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Load instances
    print(f"Loading instances (filter: {args.instances})...")
    instances = load_instances(args.instances, args.max_instances)
    print(f"Loaded {len(instances)} instance(s)")
    
    # Run Squad on each instance
    results = {}
    for i, instance in enumerate(instances, 1):
        instance_id = instance["instance_id"]
        print(f"\n[{i}/{len(instances)}] Processing {instance_id}...")
        
        result = run_squad_on_instance(instance, output_dir, args.dry_run)
        results[instance_id] = {
            "model_patch": result["model_patch"]
        }
        
        # Save intermediate results
        preds_file = output_dir / "preds.json"
        with open(preds_file, 'w') as f:
            json.dump(results, f, indent=2)
    
    # Final save
    preds_file = output_dir / "preds.json"
    with open(preds_file, 'w') as f:
        json.dump(results, f, indent=2)
    
    print(f"\n{'='*80}")
    print(f"Completed {len(results)} instances")
    print(f"Results saved to: {preds_file}")
    print(f"{'='*80}\n")
    
    return 0

if __name__ == "__main__":
    sys.exit(main())
