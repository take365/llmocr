@echo off
setlocal ENABLEDELAYEDEXPANSION

cd /d %~dp0

REM Use existing venv if present; otherwise create one
if not exist .venv (
  echo Creating virtualenv...
  py -3 -m venv .venv || python -m venv .venv
)
call .venv\Scripts\activate.bat || goto :eof

echo Installing dependencies if needed...
python -m pip install --upgrade pip >NUL 2>&1
pip install openai python-dotenv pillow pymupdf >NUL

if "%OPENAI_API_KEY%"=="" (
  echo Note: OPENAI_API_KEY is not set in process env. The script will read .env if present.
)

echo Running OCR batch...
python scripts/ocr_batch.py

endlocal
