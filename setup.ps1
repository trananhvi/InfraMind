# =============================================================================
# InfraMind - Windows Setup & Run Script
# Run from the inframind\ root directory:  .\setup.ps1
# =============================================================================

$ErrorActionPreference = "Stop"

function OK   { param($m) Write-Host "  [OK]  $m" -ForegroundColor Green }
function FAIL { param($m) Write-Host "  [!!]  $m" -ForegroundColor Red; exit 1 }
function INFO { param($m) Write-Host "  [..]  $m" -ForegroundColor Cyan }
function HEAD { param($m) Write-Host "`n$m" -ForegroundColor Yellow }

HEAD "================================================"
HEAD "  InfraMind - Setup"
HEAD "================================================"

# -- Check prerequisites -------------------------------------------------------
HEAD "Step 1: Checking prerequisites"

if (-not (Get-Command node -ErrorAction SilentlyContinue)) { FAIL "Node.js not found. Install from https://nodejs.org (v18+)" }
$nodeV = node --version; OK "Node.js $nodeV"

if (-not (Get-Command python -ErrorAction SilentlyContinue)) { FAIL "Python not found. Install from https://python.org (3.11+)" }
$pyV = python --version 2>&1; OK $pyV

if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { FAIL "npm not found (comes with Node.js)" }
OK "npm found"

# -- Backend -------------------------------------------------------------------
HEAD "Step 2: Setting up Python backend"

Set-Location backend

INFO "Creating virtual environment..."
python -m venv venv
if ($LASTEXITCODE -ne 0) { FAIL "venv creation failed" }
OK "Virtual environment created"

INFO "Installing Python dependencies..."
.\venv\Scripts\python -m pip install --upgrade pip --quiet
.\venv\Scripts\pip install -r requirements.txt --quiet
if ($LASTEXITCODE -ne 0) { FAIL "pip install failed" }
OK "Python dependencies installed"

if (-not (Test-Path ".env")) {
    Copy-Item ".env.example" ".env"
    INFO "Created .env from template - edit backend\.env to add your ANTHROPIC_API_KEY"
}

Set-Location ..

# -- Frontend ------------------------------------------------------------------
HEAD "Step 3: Setting up React frontend"

Set-Location frontend

INFO "Installing npm dependencies..."
npm install --silent
if ($LASTEXITCODE -ne 0) { FAIL "npm install failed" }
OK "npm dependencies installed"

Set-Location ..

# -- Done ----------------------------------------------------------------------
HEAD "================================================"
Write-Host "  Setup complete!" -ForegroundColor Green
HEAD "================================================"
Write-Host ""
Write-Host "  To run InfraMind, open TWO terminals:" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Terminal 1 - Backend:"
Write-Host "    cd backend"                                  -ForegroundColor White
Write-Host "    .\venv\Scripts\activate"                     -ForegroundColor White
Write-Host "    python main.py"                              -ForegroundColor White
Write-Host ""
Write-Host "  Terminal 2 - Frontend (dev mode):"
Write-Host "    cd frontend"                                 -ForegroundColor White
Write-Host "    npm run dev"                                  -ForegroundColor White
Write-Host ""
Write-Host "  Then open: http://localhost:3000"              -ForegroundColor Green
Write-Host ""
Write-Host "  To enable AI diagnosis, edit backend\.env and add:"
Write-Host "    ANTHROPIC_API_KEY=sk-ant-..."                -ForegroundColor White
Write-Host ""
