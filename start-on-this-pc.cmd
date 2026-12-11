@echo off
setlocal
cd /d "%~dp0"
set "NX_DESKTOP=%USERPROFILE%\OneDrive\Desktop"
set "NX_PYTHON=%NX_DESKTOP%\snap-class\.venv\Scripts\python.exe"
if exist ".venv\Scripts\python.exe" set "NX_PYTHON=%CD%\.venv\Scripts\python.exe"
if not exist "%NX_PYTHON%" (
  echo Python environment missing. Run setup.ps1 first.
  exit /b 1
)
"%NX_PYTHON%" -m scripts.check_database_config
if errorlevel 1 exit /b 1
set "NX_PORT=8001"
if not "%~1"=="" set "NX_PORT=%~1"
echo Starting Nexusclass AI at http://127.0.0.1:%NX_PORT%/
"%NX_PYTHON%" -m uvicorn app.main:app --host 127.0.0.1 --port "%NX_PORT%"
exit /b %ERRORLEVEL%
