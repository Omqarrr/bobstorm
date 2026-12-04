@echo off
REM start.bat - launches all bob_squad components in separate windows
REM Usage: double-click, or from cmd/UCRT64: start.bat

cd /d "%~dp0"

IF NOT EXIST ".env" (
    echo WARNING: .env not found - BOB_API_KEY / GITHUB_TOKEN may be missing.
)

echo.
echo ======================================
echo   bob_squad - starting all components
echo ======================================
echo.

echo [1/3] Webhook server  -^> http://127.0.0.1:8000
start "bob_squad | webhook :8000"   cmd /k ".venv\Scripts\uvicorn.exe webhook_server:app --port 8000"

timeout /t 2 /nobreak >nul

echo [2/3] ngrok tunnel    -^> http://127.0.0.1:8000
start "bob_squad | ngrok"           cmd /k "ngrok http 8000"

echo [3/3] Streamlit UI    -^> http://localhost:8501
start "bob_squad | streamlit :8501" cmd /k ".venv\Scripts\streamlit.exe run app.py --server.port 8501"

echo.
echo All components launched in separate windows.
echo   Webhook  : http://127.0.0.1:8000
echo   UI       : http://localhost:8501
echo   ngrok    : see the ngrok window for the public https://*.ngrok-free.app URL
echo              copy that URL into your GitHub webhook settings.
echo.
