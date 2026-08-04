@echo off
cd /d "%~dp0"
rem Host/port can be overridden via QUANT_WEB_HOST / QUANT_WEB_PORT env vars
if defined QUANT_WEB_PORT (set "PORT=%QUANT_WEB_PORT%") else (set "PORT=8000")
if defined QUANT_WEB_HOST (set "HOST=%QUANT_WEB_HOST%") else (set "HOST=127.0.0.1")
echo [QuantA] Starting web server...
echo [QuantA] Visit http://%HOST%:%PORT% in your browser
echo.
python -m uvicorn web.app:app --host %HOST% --port %PORT%
pause
