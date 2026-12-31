@echo off
setlocal
set "PROJECT_ROOT=%~dp0"
cd /d "%PROJECT_ROOT%"

if exist ".venv\Scripts\python.exe" goto :install
where py >nul 2>nul
if not errorlevel 1 (
  echo [1/3] Creating Python virtual environment...
  py -3 -m venv .venv
  if errorlevel 1 goto :fail
  goto :install
)
where python >nul 2>nul
if errorlevel 1 (
  echo Python 3.11 or newer was not found. Install Python and enable PATH.
  pause
  exit /b 1
)
echo [1/3] Creating Python virtual environment...
python -m venv .venv
if errorlevel 1 goto :fail

:install
"%PROJECT_ROOT%\.venv\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
  echo Python 3.11 or newer is required for this project.
  pause
  exit /b 1
)
echo [2/3] Installing backend dependencies...
"%PROJECT_ROOT%\.venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :fail
"%PROJECT_ROOT%\.venv\Scripts\python.exe" -m pip install -r "%PROJECT_ROOT%\backend\requirements.txt"
if errorlevel 1 goto :fail

echo [3/3] Starting ContractSentry at http://127.0.0.1:8000
powershell -NoProfile -Command "$tcp = Test-NetConnection -ComputerName 127.0.0.1 -Port 8000 -InformationLevel Quiet -WarningAction SilentlyContinue; if ($tcp) { exit 2 } else { exit 0 }"
if errorlevel 2 goto :portbusy
if errorlevel 1 goto :fail
echo Starting the local API service in a separate terminal...
start "ContractSentry API" /D "%PROJECT_ROOT%backend" "%ComSpec%" /k ""%PROJECT_ROOT%.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
echo Waiting for the application to become ready...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ready=$false; for($i=0; $i -lt 40; $i++){ try { $r=Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8000/' -TimeoutSec 2; if($r.StatusCode -eq 200){$ready=$true; break} } catch {}; Start-Sleep -Milliseconds 500 }; if(-not $ready){exit 1}"
if errorlevel 1 goto :fail
echo Application is ready. Opening the sign-in page...
start "" http://127.0.0.1:8000
echo.
echo ContractSentry is running. Keep the separate "ContractSentry API" terminal open.
echo Close that API terminal window when you want to stop the service.
exit /b 0

:portbusy
echo.
echo Port 8000 is already in use. Close the previous ContractSentry API terminal, then run this file again.
pause
exit /b 2

:fail
echo.
echo Setup failed. Check Python and internet access, then run this file again.
pause
exit /b 1
