# Reproduction Guide

Complete step-by-step instructions to reproduce the Squad SWE-EVO benchmark run.

## Prerequisites

### Required Software

- **Operating System:** Windows 10/11 with WSL2, macOS, or Linux
- **Docker Desktop:** Latest version (WSL2 backend on Windows)
- **Python:** 3.10 or later
- **Git:** Latest version
- **Copilot CLI:** With Squad agent access

### Hardware Requirements

- **CPU:** 8+ cores recommended
- **RAM:** 16 GB minimum, 32 GB recommended
- **Disk:** 100 GB free space
  - ~20 GB for repositories
  - ~50-80 GB for Docker images (evaluation phase)
  - ~10 GB for results and logs
- **Network:** Stable connection for cloning repos and Docker pulls

### Estimated Time

- **Setup:** 30 minutes
- **Full benchmark run:** 12-18 hours (48 instances × ~17.8 min avg)
- **Evaluation:** 2-6 hours (Linux only, requires Docker)

## Setup (30 minutes)

### 1. Install Dependencies

#### On Windows:

```powershell
# 1. Install Docker Desktop with WSL2 backend
# Download from: https://www.docker.com/products/docker-desktop

# 2. Verify Docker is running
docker --version
docker ps

# 3. Install Python 3.10+ (if not already installed)
# Download from: https://www.python.org/downloads/

# 4. Install Git
# Download from: https://git-scm.com/download/win
```

#### On macOS:

```bash
# 1. Install Docker Desktop
# Download from: https://www.docker.com/products/docker-desktop

# 2. Install Python 3.10+
brew install python@3.10

# 3. Install Git
brew install git
```

#### On Linux (Ubuntu/Debian):

```bash
# 1. Install Docker
curl -fsSL https://get.docker.com -o get-docker.sh
sudo sh get-docker.sh
sudo usermod -aG docker $USER
# Log out and back in

# 2. Install Python 3.10+
sudo apt update
sudo apt install python3.10 python3-pip

# 3. Git is usually pre-installed
git --version
```

### 2. Clone SWE-EVO Repository

```bash
# Create working directory
mkdir -p ~/swe-evo-benchmark
cd ~/swe-evo-benchmark

# Clone SWE-EVO
git clone https://github.com/SWE-EVO/SWE-EVO.git
cd SWE-EVO/SWE-bench

# Install swebench package
pip install -e .
```

### 3. Download Dataset

The SWE-EVO dataset is hosted on HuggingFace. Two options:

#### Option A: Download HuggingFace Dataset

```bash
cd ~/swe-evo-benchmark/SWE-EVO

# Install HuggingFace datasets library
pip install datasets

# Download dataset
python -c "
from datasets import load_dataset
dataset = load_dataset('SWE-EVO/SWE-EVO', split='test')
dataset.save_to_disk('hf_out/hf_dataset')
"
```

#### Option B: Use Pre-Converted JSON Files

```bash
# If this benchmark repo provides output_final/*.json files:
cd ~/swe-evo-benchmark
git clone https://github.com/tamirdresher/squad-swe-evo-benchmark.git
# Use the JSON files in squad-swe-evo-benchmark/dataset/ (if provided)
```

### 4. Convert Dataset to JSON (if using Option A)

```bash
cd ~/swe-evo-benchmark/SWE-EVO

# Create conversion script
cat > convert_dataset.py << 'EOF'
import json
import glob
import os
from datasets import load_from_disk
import numpy as np

def convert_numpy(obj):
    """Recursively convert numpy arrays/scalars to native Python types"""
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    elif isinstance(obj, np.generic):
        return obj.item()
    elif isinstance(obj, dict):
        return {k: convert_numpy(v) for k, v in obj.items()}
    elif isinstance(obj, (list, tuple)):
        return [convert_numpy(item) for item in obj]
    else:
        return obj

# Load dataset
dataset = load_from_disk('hf_out/hf_dataset')

# Create output directory
os.makedirs('output_final', exist_ok=True)

# Convert each instance
for i, instance in enumerate(dataset):
    instance_id = instance['instance_id']
    
    # Convert numpy arrays
    instance_clean = convert_numpy(instance)
    
    # Save to JSON
    output_file = f'output_final/{instance_id}.json'
    with open(output_file, 'w') as f:
        json.dump(instance_clean, f, indent=2)
    
    print(f'[{i+1}/48] {instance_id}')

print('\nConversion complete! 48 instances in output_final/')
EOF

python convert_dataset.py
```

**Expected output:** 48 JSON files in `output_final/` directory

### 5. Verify Setup

```bash
cd ~/swe-evo-benchmark/SWE-EVO

# Check that output_final/ has 48 JSON files
ls output_final/*.json | wc -l
# Should output: 48

# Examine one instance
cat output_final/conan-io__conan_2.0.14_2.0.15.json | head -20
```

## Running the Benchmark (12-18 hours)

### 1. Create Squad Adapter

```bash
cd ~/swe-evo-benchmark
mkdir -p squad-adapter
cd squad-adapter

# Create run_squad.py
# Copy from: https://github.com/tamirdresher/squad-swe-evo-benchmark/blob/main/adapter/run_squad.py
curl -o run_squad.py https://raw.githubusercontent.com/tamirdresher/squad-swe-evo-benchmark/main/adapter/run_squad.py

# Or create manually (see adapter source code)
```

### 2. Run Full Benchmark

```bash
cd ~/swe-evo-benchmark/squad-adapter

# Create output directory
mkdir -p ../results/squad-default

# Run adapter (this takes 12-18 hours)
python run_squad.py
```

**What happens:**
1. Loads all 48 instances from `../SWE-EVO/output_final/`
2. For each instance:
   - Constructs Squad prompt from SRS
   - Clones repository to temp directory
   - Checks out base commit
   - Runs `copilot --yolo -p <prompt>`
   - Captures `git diff <base_commit>`
   - Saves patch to `../results/squad-default/preds.json`
   - Cleans up temp directory
3. Progress saved incrementally (resume-safe)

### 3. Monitor Progress

Open a separate terminal:

```bash
cd ~/swe-evo-benchmark/squad-adapter

# Create monitor script
cat > monitor_progress.py << 'EOF'
import json
import os

# Load predictions
preds_file = '../results/squad-default/preds.json'
if not os.path.exists(preds_file):
    print("No predictions yet")
    exit(0)

with open(preds_file) as f:
    preds = json.load(f)

total = 48
completed = len(preds)
percentage = (completed / total) * 100

print(f"Progress: {completed} / {total} ({percentage:.1f}%)")
print(f"Remaining: {total - completed} instances")

# List completed instances
for instance_id, pred in sorted(preds.items()):
    patch_size = len(pred['model_patch'])
    status = "OK" if patch_size > 0 else "EMPTY"
    print(f"  [{status}] {instance_id} ({patch_size:,} bytes)")
EOF

# Run every hour to check progress
watch -n 3600 python monitor_progress.py
```

### 4. Resume if Interrupted

If the benchmark is interrupted:

```bash
# Check how many instances completed
python monitor_progress.py

# Re-run adapter - it will skip completed instances
python run_squad.py
```

The adapter checks `preds.json` and skips instances already present.

## Evaluation (2-6 hours, Linux only)

**Note:** This step requires Linux due to the `resource` module dependency.

### On Linux:

```bash
cd ~/swe-evo-benchmark/SWE-EVO/SWE-bench

# Run evaluation
python evaluate_instance.py \
    --trajectories_path ../../results/squad-default/preds.json \
    --scaffold SWE-agent \
    --max_workers 4

# Save output
python evaluate_instance.py \
    --trajectories_path ../../results/squad-default/preds.json \
    --scaffold SWE-agent \
    --max_workers 4 \
    2>&1 | tee ../../results/squad-default/eval_output.txt
```

### On Windows/macOS:

Transfer `preds.json` to a Linux machine or cloud VM:

```bash
# On Windows/macOS: Upload to cloud
scp results/squad-default/preds.json user@linux-vm:~/

# On Linux VM:
cd ~/
git clone https://github.com/SWE-EVO/SWE-EVO.git
cd SWE-EVO/SWE-bench
pip install -e .

python evaluate_instance.py \
    --trajectories_path ~/preds.json \
    --scaffold SWE-agent \
    --max_workers 4
```

## Results Analysis

### Extract Metrics

After evaluation completes:

```bash
cd ~/swe-evo-benchmark/results/squad-default

# Parse Fix Rate and Resolved Rate from eval_output.txt
grep -E "Fix Rate|Resolved Rate" eval_output.txt

# Example output:
# Fix Rate: 0.XX
# Resolved Rate: 0.YY
```

### Per-Instance Breakdown

```bash
# Fully resolved instances (100% tests pass)
cat evaluation_results.json | jq '.instances[] | select(.fix_rate == 1.0)'

# Failed instances (0% tests pass)
cat evaluation_results.json | jq '.instances[] | select(.fix_rate == 0.0)'

# Partial success instances
cat evaluation_results.json | jq '.instances[] | select(.fix_rate > 0 and .fix_rate < 1)'
```

### Timing Analysis

```bash
cd ~/swe-evo-benchmark/squad-adapter

# Create timing summary
python << EOF
import json
import datetime

with open('../results/squad-default/preds.json') as f:
    preds = json.load(f)

print("Instance,Patch Size (bytes),Status")
for instance_id, pred in sorted(preds.items()):
    patch_size = len(pred['model_patch'])
    status = "completed" if patch_size > 0 else "empty_patch"
    print(f"{instance_id},{patch_size},{status}")
EOF
```

## Publication

### Prepare Repository

```bash
cd ~/swe-evo-benchmark
mkdir -p publication/{results,patches,adapter,logs,docs}

# Copy core files
cp results/squad-default/preds.json publication/results/
cp squad-adapter/run_squad.py publication/adapter/

# Extract individual patches
python << EOF
import json
import os

with open('results/squad-default/preds.json') as f:
    preds = json.load(f)

for instance_id, pred in preds.items():
    patch_file = f'publication/patches/{instance_id}.patch'
    with open(patch_file, 'w') as f:
        f.write(pred['model_patch'])

print(f"Extracted {len(preds)} patches")
EOF
```

### Create README

See [`README.md`](../README.md) template in this repository.

### Push to GitHub

```bash
cd ~/swe-evo-benchmark/publication

# Initialize Git repository
git init
git add .
git commit -m "Initial commit: Squad SWE-EVO benchmark results"

# Create GitHub repository (via web interface or gh CLI)
gh repo create squad-swe-evo-benchmark --public

# Push
git remote add origin https://github.com/YOUR_USERNAME/squad-swe-evo-benchmark.git
git branch -M main
git push -u origin main
```

## Troubleshooting

### Benchmark Issues

#### Issue: Copilot CLI not found

```bash
# Install Copilot CLI
# See: https://docs.github.com/en/copilot/using-github-copilot/using-github-copilot-in-the-command-line

# Verify installation
copilot --version
```

#### Issue: Git clone fails (network timeout)

```bash
# Configure Git to use longer timeout
git config --global http.lowSpeedLimit 1000
git config --global http.lowSpeedTime 600

# Retry
python run_squad.py
```

#### Issue: Instance times out (>3600s)

**Expected:** Some instances may timeout

**Behavior:** Adapter saves empty patch and continues

**Investigation:** Check Copilot logs for that instance (printed to stdout during run)

#### Issue: Out of disk space

```bash
# Check disk usage
df -h

# Clean up temp directories
rm -rf /tmp/squad_*

# Re-run adapter
python run_squad.py
```

### Evaluation Issues

See [`docs/EVALUATION.md`](docs/EVALUATION.md) for detailed troubleshooting.

## Variations

### Parallel Execution (Advanced)

```python
# Modify run_squad.py to use multiprocessing
from multiprocessing import Pool

def process_instance(instance):
    # ... existing logic ...

def main():
    instances = load_instances()
    with Pool(processes=4) as pool:
        pool.map(process_instance, instances)
```

**Risks:**
- Copilot CLI may not be multi-instance safe
- Increased memory pressure
- Harder to debug failures

**Benefit:**
- ~4x faster (15 hours → 4 hours with 4 workers)

### Custom Prompts

Modify `construct_squad_prompt()` in `run_squad.py`:

```python
def construct_squad_prompt_custom(instance):
    # Add domain-specific context
    repo_type = detect_repo_type(instance['repo'])
    
    prompt = f"""
You are working on evolving a {repo_type} codebase.

{repo_type} best practices:
{get_best_practices(repo_type)}

## SRS

{instance['problem_statement']}

...
"""
    return prompt
```

### Tuned Squad (Phase 5)

Pre-seed `.squad/decisions.md` with domain knowledge:

```bash
# Before running benchmark
cat > ~/.squad/decisions.md << 'EOF'
### Decision: Django Migration Patterns
When working with Django:
- Always create migrations for model changes
- Run `python manage.py makemigrations`
- Test migrations with `python manage.py migrate --dry-run`

### Decision: DVC Configuration
DVC projects use `.dvc/config` for:
- Remote storage configuration
- Cache settings
- Lock file management
EOF

# Run benchmark with tuned Squad
python run_squad.py
```

## Expected Results

Based on this run:

- **Completion Rate:** 100% (48/48 instances)
- **Empty Patches:** ~6% (3/48 instances)
- **Average Time:** ~17.8 minutes per instance
- **Total Time:** ~15 hours for full run

Evaluation metrics (Fix Rate, Resolved Rate) pending Linux evaluation.

## Questions?

- **Setup issues:** See each tool's documentation (Docker, Python, Git)
- **Adapter issues:** Open issue at https://github.com/tamirdresher/squad-swe-evo-benchmark/issues
- **Evaluation issues:** See https://github.com/SWE-EVO/SWE-EVO/issues

---

**Last Updated:** 2024-07-06  
**Tested Platforms:** Windows 11 (WSL2), Ubuntu 22.04
