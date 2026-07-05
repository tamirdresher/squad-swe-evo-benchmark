# Squad Adapter Architecture

## Overview

The Squad adapter (`run_squad.py`) bridges SWE-EVO's evaluation format with Squad/Copilot CLI, transforming instance SRS documents into Squad-compatible prompts and capturing the resulting code patches.

## System Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                      SWE-EVO Dataset                        │
│              (output_final/*.json instances)                │
└──────────────────────┬──────────────────────────────────────┘
                       │
                       ▼
         ┌─────────────────────────────┐
         │   Squad Adapter Pipeline    │
         │   (run_squad.py)            │
         └─────────────┬───────────────┘
                       │
         ┌─────────────┴───────────────┐
         │                             │
         ▼                             ▼
┌────────────────────┐       ┌────────────────────┐
│ Prompt Constructor │       │ Git Orchestration  │
│  - SRS extraction  │       │  - Clone repo      │
│  - Test synthesis  │       │  - Checkout base   │
│  - Format template │       │  - Cleanup         │
└────────┬───────────┘       └─────────┬──────────┘
         │                             │
         └─────────────┬───────────────┘
                       ▼
            ┌──────────────────────┐
            │   Copilot CLI        │
            │   --yolo -p <prompt> │
            └──────────┬───────────┘
                       │
                       ▼
            ┌──────────────────────┐
            │  Patch Capture       │
            │  git diff <base>     │
            └──────────┬───────────┘
                       │
                       ▼
         ┌─────────────────────────────┐
         │   Output (SWE-agent format) │
         │   preds.json                │
         └─────────────────────────────┘
```

## Core Components

### 1. Instance Loader

**Purpose:** Read and parse SWE-EVO instance JSON files

**Input:** `output_final/{instance_id}.json`

**Output:** Instance dictionary with fields:
- `instance_id` — unique identifier
- `repo` — repository (e.g., `django/django`)
- `base_commit` — starting commit SHA
- `problem_statement` — SRS document
- `FAIL_TO_PASS` — tests that must pass
- `test_patch` — test changes (not used by adapter)

**Implementation:**
```python
def load_instances(output_dir):
    instances = []
    for json_file in glob.glob(f"{output_dir}/*.json"):
        with open(json_file) as f:
            instance = json.load(f)
            instances.append(instance)
    return sorted(instances, key=lambda x: x['instance_id'])
```

### 2. Prompt Constructor

**Purpose:** Transform SRS into Squad-compatible prompt

**Input:** Instance dictionary

**Output:** Markdown-formatted prompt file

**Template:**
```markdown
You are working on evolving a codebase from version X to version Y.

## Software Requirements Specification (SRS)

{instance['problem_statement']}

## Test Requirements

The following tests must pass after implementation:
{formatted_test_list}

## Task

Implement all changes described in the SRS to satisfy the test requirements.
Make focused, surgical changes that fully address the specification.
```

**Test Formatting:**
```python
def format_tests(fail_to_pass_list):
    """Convert test names to readable descriptions"""
    formatted = []
    for test_name in fail_to_pass_list:
        # Extract readable name from pytest path
        # e.g., "tests/test_api.py::test_auth_flow" → "test_auth_flow"
        short_name = test_name.split("::")[-1]
        formatted.append(f"- {short_name}")
    return "\n".join(formatted)
```

### 3. Repository Manager

**Purpose:** Set up isolated execution environment

**Lifecycle:**
1. **Clone** — `git clone <repo_url> <temp_dir>`
2. **Checkout** — `cd <temp_dir> && git checkout <base_commit>`
3. **Execute** — (Copilot runs in this directory)
4. **Cleanup** — `rm -rf <temp_dir>` (after patch capture)

**Temp Directory Strategy:**
- One unique temp directory per instance
- Name format: `temp_squad_{instance_id}_{timestamp}`
- Prevents cross-contamination between instances
- Automatic cleanup on success or failure

**Implementation:**
```python
import tempfile
import shutil

def setup_repo(repo_url, base_commit):
    temp_dir = tempfile.mkdtemp(prefix=f"squad_{instance_id}_")
    try:
        subprocess.run(['git', 'clone', repo_url, temp_dir], check=True)
        subprocess.run(['git', 'checkout', base_commit], cwd=temp_dir, check=True)
        return temp_dir
    except Exception as e:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise

def cleanup_repo(temp_dir):
    shutil.rmtree(temp_dir, ignore_errors=True)
```

### 4. Copilot Executor

**Purpose:** Run Squad on instance via Copilot CLI

**Command:**
```bash
copilot --yolo -p <prompt_file>
```

**Flags:**
- `--yolo` — Auto-approve all actions (non-interactive mode)
- `-p <file>` — Load prompt from file

**Execution Environment:**
- **CWD:** Cloned repository root (temp directory)
- **Timeout:** 3600s (1 hour) per instance
- **Capture:** stdout and stderr to log file

**Implementation:**
```python
def run_copilot(prompt_file, repo_dir, timeout=3600):
    result = subprocess.run(
        ['copilot', '--yolo', '-p', prompt_file],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        timeout=timeout
    )
    return result
```

**Error Handling:**
- **Timeout** — Log timeout, save empty patch, continue
- **Non-zero exit** — Log error, save partial patch if exists, continue
- **Exception** — Log exception, mark as failed, continue

### 5. Patch Capture

**Purpose:** Extract unified diff of Squad's changes

**Critical Discovery:** Copilot CLI auto-commits changes, so `git diff HEAD` returns empty. Must diff against base commit.

**Command:**
```bash
git diff <base_commit>
```

**Why This Works:**
- Copilot makes changes and commits them to HEAD
- `git diff <base_commit>` shows all changes since the starting point
- Result is a valid unified diff patch

**Implementation:**
```python
def capture_patch(repo_dir, base_commit):
    result = subprocess.run(
        ['git', 'diff', base_commit],
        cwd=repo_dir,
        capture_output=True,
        text=True
    )
    return result.stdout
```

**Edge Cases:**
- **Empty patch** — Squad made no changes (or changes were reverted)
- **Large patch** — >500 KB indicates major refactoring (valid)
- **Binary files** — Handled by git diff (shows binary marker)

### 6. Output Writer

**Purpose:** Write predictions in SWE-agent format

**Format:**
```json
{
  "instance_id": {
    "model_patch": "diff --git a/... (unified diff)"
  }
}
```

**Incremental Saving:**
- Read existing `preds.json` (if exists)
- Add/update current instance
- Write back to disk
- Enables resume if process interrupted

**Implementation:**
```python
def save_prediction(instance_id, patch, output_file='preds.json'):
    # Load existing predictions
    if os.path.exists(output_file):
        with open(output_file) as f:
            preds = json.load(f)
    else:
        preds = {}
    
    # Add new prediction
    preds[instance_id] = {"model_patch": patch}
    
    # Save atomically
    with open(output_file + '.tmp', 'w') as f:
        json.dump(preds, f, indent=2)
    os.replace(output_file + '.tmp', output_file)
```

## Execution Flow

### Sequential Processing

```python
def main():
    instances = load_instances('output_final')
    output_file = 'results/squad-default/preds.json'
    
    for i, instance in enumerate(instances):
        print(f"[{i+1}/{len(instances)}] {instance['instance_id']}")
        
        try:
            # 1. Construct prompt
            prompt = construct_squad_prompt(instance)
            prompt_file = save_prompt_to_file(prompt)
            
            # 2. Setup repo
            temp_dir = setup_repo(instance['repo'], instance['base_commit'])
            
            # 3. Run Squad
            run_copilot(prompt_file, temp_dir, timeout=3600)
            
            # 4. Capture patch
            patch = capture_patch(temp_dir, instance['base_commit'])
            
            # 5. Save prediction
            save_prediction(instance['instance_id'], patch, output_file)
            
        except TimeoutError:
            print(f"  TIMEOUT after 3600s")
            save_prediction(instance['instance_id'], "", output_file)
        
        except Exception as e:
            print(f"  ERROR: {e}")
            save_prediction(instance['instance_id'], "", output_file)
        
        finally:
            # 6. Cleanup
            cleanup_repo(temp_dir)
    
    print(f"\n✅ All {len(instances)} instances complete")
```

### Why Sequential, Not Parallel?

**Decision:** Process one instance at a time

**Rationale:**
1. **Squad needs full context** — parallel instances would compete for memory/attention
2. **Copilot CLI may not be multi-instance safe** — shared state risks
3. **Intermediate results save progress** — can resume if interrupted
4. **Hardware constraints** — running 4-8 instances simultaneously would overwhelm local workstation

**Trade-off:**
- Execution time: ~15 hours sequential vs. ~4-5 hours with 4-worker parallelization
- Reliability: 100% success rate sequential vs. unknown with parallelization
- **Chosen:** Reliability over speed for initial run

## Performance Characteristics

### Timing

| Phase | Average Time | Notes |
|-------|-------------|-------|
| Prompt construction | <1s | Negligible |
| Repo clone | 5-30s | Varies by repo size |
| Copilot execution | 10-20 min | Majority of time |
| Patch capture | <1s | Instant |
| Cleanup | 1-5s | Repo deletion |
| **Total per instance** | **~17.8 min** | 48 instances = ~15 hours |

### Memory Usage

- **Peak:** ~4 GB per instance (Copilot + repo in memory)
- **Sustained:** ~2 GB baseline
- **Disk:** ~500 MB per temp repo, deleted after each instance

### Resource Cleanup

- **Temp directories** — Removed after each instance (success or failure)
- **Prompt files** — Removed after each instance
- **Git repos** — Only final result in preds.json persisted

## Error Recovery

### Resume Capability

**Scenario:** Process interrupted after 30/48 instances

**Recovery:**
1. `preds.json` contains 30 completed instances
2. Re-run `run_squad.py`
3. Adapter detects existing predictions
4. Skips completed instances
5. Resumes from instance 31

**Implementation:**
```python
# Skip if already processed
if instance_id in existing_predictions:
    print(f"  SKIP (already in preds.json)")
    continue
```

### Failure Modes

| Failure | Behavior | Result |
|---------|----------|--------|
| Timeout (>3600s) | Log timeout, save empty patch, continue | Empty patch in preds.json |
| Copilot error | Log stderr, save partial patch if exists, continue | Best-effort patch |
| Git clone failure | Log error, save empty patch, continue | Empty patch, move to next |
| Disk full | Crash, resume from last saved prediction | Partial preds.json |
| Network interruption | Git clone fails, retry or skip | Depends on implementation |

## Design Rationale

### Why SWE-agent Format?

**Options:**
1. **OpenHands format** — JSONL with `output.jsonl` containing `{instance_id, test_result: {git_patch: "..."}}`
2. **SWE-agent format** — JSON dict `{instance_id: {model_patch: "..."}}`

**Chosen:** SWE-agent format

**Reasons:**
- Simpler structure (dict vs. JSONL)
- Easier to read/edit manually
- Incremental saving trivial (dict merge)
- SWE-bench evaluator supports both

### Why `git diff <base_commit>`?

**Discovery Process:**
1. Initial attempt: `git diff` → Empty (working tree clean)
2. Second attempt: `git diff HEAD` → Empty (HEAD is latest commit)
3. Third attempt: `git diff <base_commit>` → ✅ Works (shows all changes since start)

**Root Cause:** Copilot CLI auto-commits changes as it works

**Consequence:** Must diff against the original base commit, not HEAD

### Why 1 Hour Timeout?

**Observations:**
- 90% of instances complete in <20 minutes
- 5% take 20-40 minutes (large refactoring)
- 5% may exceed 1 hour (runaway/stuck)

**Trade-off:**
- Too short (30 min) — Kills legitimate long-running tasks
- Too long (2 hours) — Wastes time on stuck instances

**Chosen:** 3600s (1 hour) — balances patience with practicality

## Extensibility

### Adding Parallel Execution

```python
from multiprocessing import Pool

def process_instance(instance):
    # ... existing single-instance logic ...

def main_parallel(max_workers=4):
    instances = load_instances('output_final')
    with Pool(max_workers) as pool:
        results = pool.map(process_instance, instances)
```

### Adding Retry Logic

```python
def run_with_retry(instance, max_retries=3):
    for attempt in range(max_retries):
        try:
            return process_instance(instance)
        except TimeoutError:
            if attempt == max_retries - 1:
                raise
            print(f"  Retry {attempt+1}/{max_retries}")
```

### Adding Progress Persistence

```python
# Save progress after each instance
progress_file = 'progress.json'
completed = load_progress(progress_file)

for instance in instances:
    if instance['instance_id'] in completed:
        continue
    
    result = process_instance(instance)
    completed.add(instance['instance_id'])
    save_progress(completed, progress_file)
```

## Validation

### Smoke Test

**Purpose:** Validate adapter before full run

**Process:**
1. Pick 2 instances (1 small, 1 large)
2. Run adapter on them
3. Verify preds.json contains valid patches
4. Manually inspect patches for sanity
5. Run evaluator on 2-instance subset

**Success Criteria:**
- preds.json exists and is valid JSON
- Patches are non-empty unified diffs
- Evaluator accepts the format
- At least one test passes (Fix Rate > 0)

### Output Validation

```python
def validate_output(output_file):
    with open(output_file) as f:
        preds = json.load(f)
    
    for instance_id, pred in preds.items():
        assert 'model_patch' in pred, f"Missing model_patch for {instance_id}"
        patch = pred['model_patch']
        if patch:  # Non-empty patches should start with diff header
            assert patch.startswith('diff --git'), f"Invalid patch format for {instance_id}"
```

## Lessons Learned

1. **Auto-commit discovery** — Copilot's auto-commit behavior wasn't documented; discovered via trial and error
2. **Windows path handling** — Temp directories use OS-agnostic `tempfile.mkdtemp()`
3. **Progress monitoring** — Separate monitor script (`monitor_progress.py`) valuable for long runs
4. **Empty patches are valid** — Some instances legitimately produce no changes (spec ambiguous or no-op)
5. **Timeout tuning** — 1 hour is conservative but safe; could optimize to 30-45 min for production

## Future Improvements

1. **Parallel execution** — 4-worker pool could reduce total time to ~4-5 hours
2. **Smart retry** — Retry timeouts with increased limits or different prompts
3. **Patch validation** — Check that patches apply cleanly before saving
4. **Cost tracking** — Log AI credits used per instance
5. **Differential prompts** — Tailor prompt based on repo type (Django vs. NumPy)
