
@echo off
setlocal

title OCR Translator

echo [1/2] Starting FastAPI Backend...

where wsl.exe >nul 2>&1
if errorlevel 1 (
    echo [ERROR] wsl.exe was not found.
    pause
    exit /b 1
)

set "WINDOWS_BACKEND=%~dp0backend"
set "WINDOWS_BACKEND=%WINDOWS_BACKEND:\=/%"

for /f "delims=" %%i in ('wsl.exe -d Ubuntu-22.04 -- wslpath -u "%WINDOWS_BACKEND%"') do set "WSL_BACKEND=%%i"
if not defined WSL_BACKEND (
    echo [ERROR] Could not resolve the workspace backend path in WSL.
    pause
    exit /b 1
)

wsl.exe -d Ubuntu-22.04 -- test -d "%WSL_BACKEND%"
if errorlevel 1 (
    echo [ERROR] The workspace backend folder was not found in Ubuntu-22.04:
    echo %WSL_BACKEND%
    pause
    exit /b 1
)

start "OCR Translator Backend" wsl.exe -d Ubuntu-22.04 -- bash -lc "cd '%WSL_BACKEND%' && trap 'docker compose stop translator-backend turbo-ocr; wsl.exe --terminate Ubuntu-22.04' INT TERM && make run_with_local_llm && docker compose logs --follow translator-backend"

echo.
echo Waiting for Backend...

set /a RETRIES=0

:WAIT_BACKEND
curl --fail --silent --show-error --max-time 5 http://localhost:8055/health_check >nul 2>&1

if not errorlevel 1 goto BACKEND_READY

set /a RETRIES+=1
if %RETRIES% GEQ 900 goto BACKEND_FAILED

powershell.exe -NoProfile -Command "Start-Sleep -Seconds 1"
goto WAIT_BACKEND

:BACKEND_READY
echo.
echo [OK] Backend is running!

echo.
echo [2/2] Starting OCR Translator UI...

start "" "%~dp0ui\dist\OCRTranslator.exe"

echo.
echo OCR Translator started successfully.

exit /b 0

:BACKEND_FAILED
echo.
echo [ERROR] Backend failed to start!
echo Check the Backend terminal.
echo.
echo Docker status:
wsl.exe -d Ubuntu-22.04 -- bash -lc "cd '%WSL_BACKEND%' && docker compose ps && docker compose logs --tail=80 turbo-ocr translator-backend"
pause
exit /b 1
