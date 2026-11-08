@echo off
title OCR Translator

echo [1/2] Starting OCR Translator UI...

start "" "%~dp0ui\dist\OCRTranslator.exe"

timeout /t 2 /nobreak >nul

echo [2/2] Starting FastAPI Backend...

wsl.exe -d Ubuntu-22.04 -- bash -c "cd backend && make run_with_google_translate"

echo.
echo Process finished.
pause