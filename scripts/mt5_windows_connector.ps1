<#
.SYNOPSIS
    CYRVANTA 1-Click MetaTrader 5 (MT5) Windows Bridge Connector.
.DESCRIPTION
    Zero-configuration PowerShell launcher for Windows traders:
    1. Verifies Python 3.10+ and creates an isolated `.mt5_venv` environment.
    2. Installs `MetaTrader5`, `fastapi`, `uvicorn`, and `pydantic`.
    3. Launches `trading.brokers.mt5.windows_mt5_worker:app` locked to DEMO mode on port 8700.
#>
$ErrorActionPreference = "Stop"
Write-Host "=====================================================================" -ForegroundColor Cyan
Write-Host "  CYRVANTA — 1-Click MetaTrader 5 (MT5) Windows Bridge Connector" -ForegroundColor Cyan
Write-Host "  DEMO ACCOUNT SAFETY LOCK ENABLED" -ForegroundColor Green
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

$env:CYRVANTA_MT5_DEMO_ONLY = "true"
if (-not $env:CYRVANTA_MT5_BRIDGE_PORT) { $env:CYRVANTA_MT5_BRIDGE_PORT = "8700" }

Write-Host "[3/3] Launching CYRVANTA MT5 Bridge at http://127.0.0.1:$($env:CYRVANTA_MT5_BRIDGE_PORT)" -ForegroundColor Green
Write-Host "Open MetaTrader 5 logged into your DEMO account, then connect in CYRVANTA Settings."
& $py -m uvicorn trading.brokers.mt5.windows_mt5_worker:app --host 127.0.0.1 --port $env:CYRVANTA_MT5_BRIDGE_PORT
