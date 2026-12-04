@echo off
setlocal

set "PROJECT_DIR=%~dp0.."
set "UI_DIR=%PROJECT_DIR%\ui"
where uv.exe >nul 2>&1
if errorlevel 1 (
    echo ERROR: uv is required to sync and run the Windows environment.
    exit /b 1
)

pushd "%UI_DIR%"
if errorlevel 1 (
    echo ERROR: Cannot switch to the UI directory.
    exit /b 1
)

uv run --project "%PROJECT_DIR%" python main.py
set "EXIT_CODE=%ERRORLEVEL%"
popd
exit /b %EXIT_CODE%
