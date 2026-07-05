# SWE-bench Evaluation Guide

**Note:** SWE-bench evaluation requires Linux due to the `resource` module dependency. Run on a Linux machine or cloud VM.

## Prerequisites

### System Requirements

- **OS:** Linux (Ubuntu 20.04+ recommended)
- **Docker:** Installed and running
- **Python:** 3.10+
- **Disk Space:** 80-100 GB (for Docker images)
- **Memory:** 16 GB+ recommended

### Installation

```bash
# 1. Install Docker (if not already installed)
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh
sudo usermod -aG docker $USER
# Log out and back in for group membership to take effect

# 2. Clone SWE-EVO repository
git clone https://github.com/SWE-EVO/SWE-EVO.git
cd SWE-EVO/SWE-bench

# 3. Install swebench package
pip install -e .

# 4. Clone this benchmark results repository
cd ../..
git clone https://github.com/tamirdresher/squad-swe-evo-benchmark.git
```

## Running Evaluation

### Basic Evaluation

```bash
cd SWE-EVO/SWE-bench

python evaluate_instance.py \
    --trajectories_path ../../squad-swe-evo-benchmark/results/preds.json \
    --scaffold SWE-agent \
    --max_workers 4
```

**Parameters:**
- `--trajectories_path` — Path to predictions JSON (SWE-agent format)
- `--scaffold` — Agent type (`SWE-agent` or `OpenHands`)
- `--max_workers` — Parallel Docker containers (adjust based on CPU/memory)

### Expected Output

```
Loading data ...: 48it [00:05, 8.23it/s]
Evaluating trajectories: 100%|████████| 48/48 [2:15:32<00:00, 169.43s/it]

Results:
  Fix Rate: 0.XX
  Resolved Rate: 0.YY
  
Per-instance results saved to: evaluation_results.json
```

### Monitoring Progress

The evaluator will:
1. **Pull Docker images** — One per instance (50-80 GB total, ~30 minutes first time)
2. **Run tests in containers** — Merges `test_patch + model_patch`, runs test suite
3. **Calculate metrics** — Per-instance test pass ratios

**Expect:** 2-6 hours total depending on hardware and max_workers setting.

### Output Files

After evaluation completes:

```
evaluation_results.json     # Detailed per-instance results
evaluation_summary.txt      # Human-readable summary
```

## Understanding Metrics

### Fix Rate

**Definition:** Average per-instance test success ratio (partial credit)

**Calculation:**
```
Fix Rate = (1/N) × Σ (PASS / FAIL_TO_PASS)

where:
  N = number of instances
  PASS = tests from FAIL_TO_PASS that now pass
  FAIL_TO_PASS = total tests that must pass
```

**Example:**
```
Instance A: 5/10 FAIL_TO_PASS tests pass → 0.5
Instance B: 10/10 FAIL_TO_PASS tests pass → 1.0
Instance C: 0/10 FAIL_TO_PASS tests pass → 0.0

Fix Rate = (0.5 + 1.0 + 0.0) / 3 = 0.50 (50%)
```

### Resolved Rate

**Definition:** Percentage of instances fully resolved (100% tests pass)

**Calculation:**
```
Resolved Rate = (Instances with 100% pass) / N

Example from above:
  Instance B is fully resolved (1/3 instances)
  Resolved Rate = 1/3 = 0.33 (33%)
```

### Empty Patch Behavior

Instances with empty patches (no model_patch) are evaluated as:
- All FAIL_TO_PASS tests still fail
- Fix Rate contribution: 0.0
- Resolved Rate contribution: 0 (not resolved)

## Evaluation Architecture

### Docker Container Workflow

For each instance:

```
1. Pull Docker image (e.g., swevo/conan-2.0.14:latest)
2. Start container with base codebase
3. Apply test_patch (from instance) → adds/modifies test files
4. Apply model_patch (from preds.json) → Squad's code changes
5. Run test command inside container
6. Parse test output (pass/fail counts)
7. Stop and remove container
8. Record results
```

### Test Execution

```bash
# Inside Docker container
pytest <test_paths> -v --tb=short

# Output parsing
PASSED: tests that pass
FAILED: tests that fail
ERROR: tests that error (counted as fail)
```

### Metrics Calculation

```python
def calculate_fix_rate(instance_results):
    fix_rates = []
    for instance in instance_results:
        fail_to_pass = instance['FAIL_TO_PASS']  # Tests that must pass
        passed = count_passed_tests(instance['test_output'], fail_to_pass)
        fix_rates.append(passed / len(fail_to_pass))
    return sum(fix_rates) / len(fix_rates)

def calculate_resolved_rate(instance_results):
    resolved = sum(1 for r in instance_results 
                   if r['fix_rate'] == 1.0)
    return resolved / len(instance_results)
```

## Troubleshooting

### Issue: Docker image pull fails

**Symptom:**
```
Error: Failed to pull image swevo/conan-2.0.14:latest
```

**Solutions:**
1. Check internet connection
2. Verify Docker daemon is running: `sudo systemctl status docker`
3. Try manual pull: `docker pull swevo/conan-2.0.14:latest`
4. Check Docker Hub rate limits (sign in: `docker login`)

### Issue: Out of disk space

**Symptom:**
```
Error: No space left on device
```

**Solutions:**
```bash
# Check disk usage
df -h

# Clean up old Docker images
docker system prune -a

# Clean up old containers
docker container prune
```

### Issue: Permission denied (Docker)

**Symptom:**
```
PermissionError: [Errno 13] Permission denied: '/var/run/docker.sock'
```

**Solution:**
```bash
# Add user to docker group
sudo usermod -aG docker $USER

# Log out and back in, then verify
docker ps
```

### Issue: Evaluation hangs on an instance

**Symptom:** Progress bar stuck at X/48 for >1 hour

**Diagnosis:**
```bash
# Check running containers
docker ps

# Check container logs
docker logs <container_id>
```

**Solutions:**
1. Kill stuck container: `docker kill <container_id>`
2. Resume evaluation (it will retry)
3. If repeated: run that instance individually with `--instance_id <id>`

### Issue: Test output parsing fails

**Symptom:**
```
Warning: Could not parse test output for instance X
```

**Cause:** Non-standard pytest output or test framework

**Impact:** Instance gets Fix Rate = 0.0 (conservative)

**Investigation:**
```bash
# Check raw test output in results
cat evaluation_results.json | jq '.instances[] | select(.instance_id == "X")'
```

## Advanced Usage

### Evaluate Specific Instances

```bash
# Single instance
python evaluate_instance.py \
    --trajectories_path ../../preds.json \
    --scaffold SWE-agent \
    --instance_id conan-io__conan_2.0.14_2.0.15

# Multiple instances
python evaluate_instance.py \
    --trajectories_path ../../preds.json \
    --scaffold SWE-agent \
    --instance_ids conan-io__conan_2.0.14_2.0.15 dask__dask_2022.9.2_2022.10.0
```

### Parallel Workers Tuning

```bash
# Conservative (4 workers) - safe for most machines
--max_workers 4

# Aggressive (8 workers) - requires 32 GB+ RAM
--max_workers 8

# Sequential (1 worker) - safest, slowest
--max_workers 1
```

**Rule of thumb:** 1 worker per 4 GB RAM and 2 CPU cores

### Verbose Output

```bash
python evaluate_instance.py \
    --trajectories_path ../../preds.json \
    --scaffold SWE-agent \
    --max_workers 4 \
    --verbose
```

Shows:
- Docker commands executed
- Test output per instance
- Detailed parsing logs

### Dry Run (No Docker)

```bash
python evaluate_instance.py \
    --trajectories_path ../../preds.json \
    --scaffold SWE-agent \
    --dry_run
```

Validates:
- Predictions file format
- Instance data exists
- Docker images available (checks registry, doesn't pull)

## Performance Optimization

### Pre-pull Docker Images

```bash
# Pull all images before evaluation
python -c "
import json
with open('../../squad-swe-evo-benchmark/results/preds.json') as f:
    instances = json.load(f).keys()

# Load instance data to get image names
for instance_id in instances:
    with open(f'../output_final/{instance_id}.json') as f:
        instance = json.load(f)
        image = instance['image']
        print(f'Pulling {image}...')
        !docker pull {image}
"
```

### Parallel Evaluation on Multiple Machines

Split instances across machines:

**Machine 1:**
```bash
python evaluate_instance.py \
    --trajectories_path ../../preds.json \
    --scaffold SWE-agent \
    --instance_range 0-24
```

**Machine 2:**
```bash
python evaluate_instance.py \
    --trajectories_path ../../preds.json \
    --scaffold SWE-agent \
    --instance_range 24-48
```

Merge results:
```python
import json
results1 = json.load(open('results_0-24.json'))
results2 = json.load(open('results_24-48.json'))
merged = {**results1, **results2}
json.dump(merged, open('evaluation_results.json', 'w'))
```

## Expected Timeline

| Stage | Time | Notes |
|-------|------|-------|
| Docker image pulls (first run) | 30-60 min | 50-80 GB total |
| Evaluation (4 workers) | 2-3 hours | Depends on test suite sizes |
| Evaluation (1 worker) | 6-8 hours | Sequential, safest |
| Metric calculation | <1 min | Post-processing |

## Results Interpretation

### Strong Performance Signals

- Fix Rate > 0.25 (> published baselines)
- Resolved Rate > 0.10 (10%+ fully solved)
- Large patches that pass most tests (sophisticated changes)

### Weak Performance Signals

- Fix Rate < 0.10 (< half of baselines)
- Resolved Rate = 0 (no instances fully solved)
- Empty patches for >25% of instances

### Per-Instance Analysis

```bash
# Instances with 100% Fix Rate (fully resolved)
cat evaluation_results.json | jq '.instances[] | select(.fix_rate == 1.0)'

# Instances with 0% Fix Rate (failed)
cat evaluation_results.json | jq '.instances[] | select(.fix_rate == 0.0)'

# Instances with partial success (0 < Fix Rate < 1)
cat evaluation_results.json | jq '.instances[] | select(.fix_rate > 0 and .fix_rate < 1)'
```

## Comparison to Baselines

Once you have results, compare to published baselines:

| Agent | Fix Rate | Source |
|-------|----------|--------|
| Squad | **YOUR_RESULT** | This run |
| GPT-5.4 | 21-25% | SWE-EVO paper |
| OpenHands | 21% | SWE-EVO leaderboard |

## Next Steps After Evaluation

1. **Document results** — Update README.md with Fix Rate and Resolved Rate
2. **Analyze failures** — Which instances failed completely? Why?
3. **Analyze successes** — Which patterns worked? Repository types?
4. **Empty patch investigation** — Why did 3 instances produce no changes?
5. **Phase 5 (Tuned Squad)** — Pre-seed domain knowledge, re-run, compare

## Questions?

For evaluation issues:
- **SWE-EVO repo:** https://github.com/SWE-EVO/SWE-EVO/issues
- **This benchmark:** https://github.com/tamirdresher/squad-swe-evo-benchmark/issues

---

**Last Updated:** 2024-07-06  
**SWE-bench Version:** From SWE-EVO repository (latest)
