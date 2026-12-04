@echo off
setlocal
pushd "%~dp0" || goto setup_error
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto setup_error
)
.venv\Scripts\python.exe -c "import fastapi,uvicorn,purged_kfold_validation,PIL,dotenv,winrt.windows.media.ocr" >nul 2>&1
if errorlevel 1 (
    .venv\Scripts\python.exe -m pip install -r requirements-desktop.txt || goto setup_error
)
call npm.cmd ls --depth=0 --offline >nul 2>&1
if errorlevel 1 (
    call npm.cmd ci || goto setup_error
)
if not exist "node_modules\electron\dist\electron.exe" (
    node node_modules\electron\install.js || goto setup_error
)
if not exist "dist\index.html" (
    call npm.cmd run build || goto setup_error
)
call npm.cmd start
if errorlevel 1 goto setup_error
exit /b 0

:setup_error
echo.
echo TradeWise could not start. Check that Python 3.12 and Node.js 22.14 or newer are installed.
echo First-time setup needs an internet connection. Check the message above and reopen start.cmd.
pause
exit /b 1
