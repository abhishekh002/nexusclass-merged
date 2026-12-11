@echo off
setlocal
cd /d "%~dp0"
set "NX_PYTHON=%CD%\.venv\Scripts\python.exe"
if not exist "%NX_PYTHON%" set "NX_PYTHON=%USERPROFILE%\OneDrive\Desktop\snap-class\.venv\Scripts\python.exe"
if not exist "%NX_PYTHON%" (
  echo Python environment missing. Run setup.ps1 first.
  if "%~1"=="" pause
  exit /b 1
)
"%NX_PYTHON%" -B -m scripts.reset_teacher_password %*
set "NX_RESULT=%ERRORLEVEL%"
if "%~1"=="" pause
exit /b %NX_RESULT%
