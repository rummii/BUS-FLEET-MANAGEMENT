# Clone God's Eye View (MIT), apply the bus-fleet patch, install deps.
# Usage: powershell -File scripts/setup_gods_eye_view.ps1 [-Dir C:\path\gods-eye-view]
param(
    [string]$Dir = (Join-Path $env:TEMP "gods-eye-view")
)
$ErrorActionPreference = "Stop"

if (-not (Test-Path $Dir)) {
    git clone --depth 1 https://github.com/bilawalsidhu/gods-eye-view.git $Dir
}

$repoRoot = Split-Path -Parent $PSScriptRoot
$patch = Join-Path $repoRoot "integrations\gods-eye-view\gev-bus-fleet.patch"

Push-Location $Dir
try {
    # Apply only if not already applied (idempotent re-runs).
    $already = $false
    try {
        git apply --check --reverse $patch 2>$null
        $already = $LASTEXITCODE -eq 0
    } catch { $already = $false }
    if ($already) {
        Write-Host "Patch already applied."
    } else {
        git apply $patch
        Write-Host "Applied integrations/gods-eye-view/gev-bus-fleet.patch"
    }
    npm ci --no-audit --no-fund
    Write-Host ""
    Write-Host "Next steps:"
    Write-Host "  1. python -m uvicorn app.main:app --host 127.0.0.1 --port 8000   (repo root)"
    Write-Host "  2. python scripts/seed_live_gps.py                              (repo root)"
    Write-Host "  3. npm run dev   (in $Dir)  ->  http://localhost:4173"
    Write-Host "  4. Enable Transit > 'Provincial Bus Fleet (sandbox)' in the globe."
} finally {
    Pop-Location
}
