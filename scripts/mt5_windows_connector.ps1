<#
.SYNOPSIS
    CYRVANTA 1-Click MetaTrader 5 (MT5) Windows Bridge Connector (Demo & Live).
.DESCRIPTION
    Zero-configuration PowerShell launcher for Windows traders:
    1. Verifies Python 3.10+ and creates an isolated `.mt5_venv` environment.
    2. Installs `MetaTrader5`, `fastapi`, `uvicorn`, and `pydantic`.
    3. Launches `trading.brokers.mt5.windows_mt5_worker:app` on port 8700 (Demo default, or `-Live` for real accounts).
#>
param(
    [switch]$Live
)
$ErrorActionPreference = "Stop"
Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host "  CYRVANTA — MetaTrader 5 (MT5) Windows Bridge Connector" -ForegroundColor Cyan
if ($Live) {
    Write-Host "  MODE: REAL / LIVE ACCOUNT UNLOCKED (RISK ENGINE ENFORCED)" -ForegroundColor Yellow
} else {
    Write-Host "  MODE: DEMO ACCOUNT DEFAULT (pass -Live for real MT5 accounts)" -ForegroundColor Green
}
Write-Host "=====================================================================" -ForegroundColor Cyan

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Error "Python 3.10+ is required. Install from https://www.python.org/downloads/ and enable 'Add to PATH'."
    exit 1
}

if (-not (Test-Path ".mt5_venv")) {
    Write-Host "[1/3] Creating isolated virtual environment (.mt5_venv)..."
    python -m venv .mt5_venv
}

$py = ".\.mt5_venv\Scripts\python.exe"
Write-Host "[2/3] Verifying MetaTrader5 bridge dependencies..."
& $py -m pip install --quiet --upgrade pip
& $py -m pip install --quiet fastapi uvicorn MetaTrader5 pydantic

if ($Live) {
    $env:CYRVANTA_MT5_DEMO_ONLY = "false"
    $env:CYRVANTA_MT5_DEMO_ONLY_ENFORCED = "false"
} else {
    $env:CYRVANTA_MT5_DEMO_ONLY = "true"
    $env:CYRVANTA_MT5_DEMO_ONLY_ENFORCED = "true"
}
if (-not $env:CYRVANTA_MT5_BRIDGE_PORT) { $env:CYRVANTA_MT5_BRIDGE_PORT = "8700" }
if (-not $env:CYRVANTA_MT5_BRIDGE_API_KEY) {
    $env:CYRVANTA_MT5_BRIDGE_API_KEY = (& $py -c "import secrets; print(secrets.token_urlsafe(24))").Trim()
}

Write-Host "[3/3] Launching CYRVANTA MT5 Bridge at http://127.0.0.1:$($env:CYRVANTA_MT5_BRIDGE_PORT)" -ForegroundColor Green
Write-Host "Bridge API Key (paste into .env CYRVANTA_MT5_BRIDGE_API_KEY or Settings): $($env:CYRVANTA_MT5_BRIDGE_API_KEY)" -ForegroundColor Yellow
Write-Host "Keep MetaTrader 5 open with Algo Trading enabled, then save your Login/Password/Server in CYRVANTA Settings."
& $py -m uvicorn trading.brokers.mt5.windows_mt5_worker:app --host 127.0.0.1 --port $env:CYRVANTA_MT5_BRIDGE_PORT
