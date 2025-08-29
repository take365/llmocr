@echo off
setlocal ENABLEDELAYEDEXPANSION

rem Change to script directory
cd /d %~dp0

rem Select Python launcher: prefer "py -3" then fallback to "python"
set "PY=python"
py -3 -V >NUL 2>&1
if not errorlevel 1 set "PY=py -3"

echo.
echo [1/4] Creating virtualenv (.venv) if missing...
if not exist .venv ( 
  %PY% -m venv .venv
  if errorlevel 1 (
    echo Failed to create virtualenv. Ensure Python 3.11+ is installed.
    exit /b 1
  )
)

echo.
echo [2/4] Activating virtualenv...
call .venv\Scripts\activate.bat
if errorlevel 1 (
  echo Failed to activate virtualenv.
  exit /b 1
)

echo.
echo [3/4] Installing dependencies (this may take a while on first run)...
python -m pip install --upgrade pip wheel >NUL
pip install fastapi "uvicorn[standard]" python-multipart pydantic openai python-dotenv pillow pymupdf
if errorlevel 1 (
  echo Dependency installation failed.
  exit /b 1
)

echo.
echo [4/4] Starting server at http://localhost:8080/
set "PORT=8080"
if "%OPENAI_API_KEY%"=="" (
  echo Note: OPENAI_API_KEY is not set. You can enter a key in the UI.
)

rem Optionally open the browser
start "" http://localhost:%PORT%/

uvicorn backend.main:app --host 0.0.0.0 --port %PORT%

endlocal
