@echo off
title CYRVANTA — Windows MetaTrader 5 Bridge Connector (Demo & Live)
color 0B
echo ========================================================================
echo   CYRVANTA — Windows MetaTrader 5 (MT5) Bridge Connector
echo   Supports Demo accounts (default) or Real Live accounts (--live)
echo ========================================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.10+ was not found in PATH.
    echo Please install Python from https://www.python.org/downloads/ and check "Add to PATH".
    pause
    exit /b 1
)

if not exist ".mt5_venv" (
    echo [1/3] Creating isolated Python virtual environment ^(.mt5_venv^)...
    python -m venv .mt5_venv
)

echo [2/3] Installing MetaTrader5 and FastAPI bridge runtime...
call .mt5_venv\Scripts\activate.bat
python -m pip install --quiet --upgrade pip
python -m pip install --quiet fastapi uvicorn MetaTrader5 pydantic

set CYRVANTA_MT5_DEMO_ONLY=true
set CYRVANTA_MT5_DEMO_ONLY_ENFORCED=true
if /I "%~1"=="--live" (
    set CYRVANTA_MT5_DEMO_ONLY=false
    set CYRVANTA_MT5_DEMO_ONLY_ENFORCED=false
    echo [MODE] LIVE / REAL MT5 execution enabled. Ensure Risk Engine limits are verified!
) else (
    echo [MODE] DEMO-ONLY safety active. Pass --live to unlock Real MT5 accounts.
)

if "%CYRVANTA_MT5_BRIDGE_PORT%"=="" set CYRVANTA_MT5_BRIDGE_PORT=8700
if "%CYRVANTA_MT5_BRIDGE_API_KEY%"=="" (
    for /f "delims=" %%K in ('python -c "import secrets; print(secrets.token_urlsafe(24))"') do set CYRVANTA_MT5_BRIDGE_API_KEY=%%K
)

echo.
echo [3/3] Starting CYRVANTA MT5 Bridge on http://127.0.0.1:%CYRVANTA_MT5_BRIDGE_PORT%
echo Bridge Shared Secret ^(copy to .env CYRVANTA_MT5_BRIDGE_API_KEY / Settings^):
echo   %CYRVANTA_MT5_BRIDGE_API_KEY%
echo Keep MetaTrader 5 open and logged into your account with Algo Trading enabled.
echo In CYRVANTA Settings ^> Brokers, enter your Login, Password ^& Broker Server.
echo.
python -m uvicorn trading.brokers.mt5.windows_mt5_worker:app --host 127.0.0.1 --port %CYRVANTA_MT5_BRIDGE_PORT%
pause
