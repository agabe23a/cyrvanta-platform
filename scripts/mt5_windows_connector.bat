@echo off
title CYRVANTA — 1-Click MetaTrader 5 Demo Bridge Connector
color 0B
echo ========================================================================
echo   CYRVANTA — 1-Click MetaTrader 5 (MT5) Windows Bridge Connector
echo   DEMO-ONLY SAFETY ENFORCED BY DEFAULT
echo ========================================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.10+ was not found in PATH.
    echo Please install Python from https://www.python.org/downloads/ and check "Add Python to PATH".
    pause
    exit /b 1
)

if not exist ".mt5_venv" (
    echo [1/3] Creating isolated Python virtual environment (.mt5_venv)...
    python -m venv .mt5_venv
)

echo [2/3] Installing MetaTrader5 and FastAPI bridge runtime...
call .mt5_venv\Scripts\activate.bat
python -m pip install --quiet --upgrade pip
python -m pip install --quiet fastapi uvicorn MetaTrader5 pydantic

set CYRVANTA_MT5_DEMO_ONLY=true
if "%CYRVANTA_MT5_BRIDGE_PORT%"=="" set CYRVANTA_MT5_BRIDGE_PORT=8700

echo.
echo [3/3] Starting CYRVANTA MT5 Bridge on http://127.0.0.1:%CYRVANTA_MT5_BRIDGE_PORT%
echo Keep MetaTrader 5 open and logged into your DEMO account.
echo In CYRVANTA Settings ^> Brokers, enter your Login, Password ^& Server.
echo.
python -m uvicorn trading.brokers.mt5.windows_mt5_worker:app --host 127.0.0.1 --port %CYRVANTA_MT5_BRIDGE_PORT%
pause
