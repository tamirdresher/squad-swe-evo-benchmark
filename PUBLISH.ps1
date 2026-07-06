# Publication Script
# Run this manually from the publication/ directory to push to GitHub

Write-Host "============================================================"
Write-Host "Squad SWE-EVO Benchmark - Publication to GitHub"
Write-Host "============================================================`n"

# Step 1: Verify GitHub authentication
Write-Host "[1/4] Verifying GitHub authentication..."
Write-Host "Current GitHub account:"
gh auth status
Write-Host ""

# Ask user to confirm
$confirm = Read-Host "Are you authenticated as 'tamirdresher' (not tamirdresher_microsoft)? (y/n)"
if ($confirm -ne 'y') {
    Write-Host "`nPlease run:`n  gh auth switch --user tamirdresher`n"
    exit 1
}

# Step 2: Verify repository status
Write-Host "`n[2/4] Verifying repository status..."
git status

# Step 3: Create personal access token workaround
Write-Host "`n[3/4] Authentication Setup"
Write-Host "Due to Git credential caching, you may need to use a personal access token."
Write-Host "Option A: Use gh CLI's git-credential helper:"
git config --local credential.helper "!gh auth git-credential"
Write-Host "  ✓ Configured local credential helper"

Write-Host "`nOption B: Manual token (if Option A fails):"
Write-Host "  1. Go to: https://github.com/settings/tokens"
Write-Host "  2. Generate a new classic token with 'repo' scope"
Write-Host "  3. When prompted, use token as password"

# Step 4: Push
Write-Host "`n[4/4] Pushing to GitHub..."
Write-Host "Running: git push -u origin main`n"

git push -u origin main

if ($LASTEXITCODE -eq 0) {
    Write-Host "`n============================================================"
    Write-Host "✅ SUCCESS! Benchmark published to:"
    Write-Host "   https://github.com/tamirdresher/squad-swe-evo-benchmark"
    Write-Host "============================================================`n"
    
    Write-Host "Repository contents:"
    Write-Host "  - README.md (comprehensive results and methodology)"
    Write-Host "  - results/preds.json (all 48 predictions)"
    Write-Host "  - patches/ (48 individual patch files)"
    Write-Host "  - adapter/ (Squad adapter implementation)"
    Write-Host "  - docs/ (architecture, reproduction, evaluation guides)"
    Write-Host "  - logs/ (timing and status data)"
    Write-Host "  - LICENSE (MIT)`n"
} else {
    Write-Host "`n============================================================"
    Write-Host "❌ Push failed with exit code: $LASTEXITCODE"
    Write-Host "============================================================`n"
    
    Write-Host "Troubleshooting:"
    Write-Host "  1. Verify you're authenticated as 'tamirdresher':"
    Write-Host "     gh auth status"
    Write-Host "  2. Switch accounts if needed:"
    Write-Host "     gh auth switch --user tamirdresher"
    Write-Host "  3. Clear Git credential cache:"
    Write-Host "     git credential-cache exit"
    Write-Host "  4. Try push again:`n     git push -u origin main`n"
}
