@echo off
cd /d "%~dp0"
echo [QuantA] Starting web server...
echo [QuantA] Visit http://127.0.0.1:8000 in your browser
echo.
python -m uvicorn web.app:app --host 127.0.0.1 --port 8000
pause
