@echo off
setlocal
chcp 65001 > nul

echo =================================
echo     BUILD OCR TRANSLATOR
echo =================================

set "PROJECT_DIR=%~dp0.."
set "UI_DIR=%PROJECT_DIR%\ui"

cd /d "%UI_DIR%"
if errorlevel 1 (
    echo ERROR: Cannot switch to the UI directory.
    exit /b 1
)

where uv.exe >nul 2>&1
if errorlevel 1 (
    echo ERROR: uv is required to sync the Windows build environment.
    exit /b 1
)

uv sync --project "%PROJECT_DIR%" --group dev
if errorlevel 1 (
    echo ERROR: Could not install the UI, backend, and build dependencies.
    exit /b 1
)

uv run --project "%PROJECT_DIR%" --group dev python -m PyInstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --windowed ^
  --name OCRTranslator ^
  --specpath build\spec ^
  --workpath build\pyinstaller ^
  --paths "%PROJECT_DIR%" ^
  --paths "%CD%" ^
  --collect-all PySide6 ^
  --collect-all shiboken6 ^
  --collect-all paddleocr ^
  --collect-all paddlex ^
  --hidden-import ui_MainWindow ^
  --hidden-import ui_box_chat_popup ^
  --hidden-import ui_comic_popup ^
  --hidden-import ui_screen_popup ^
  --hidden-import ui_setting_popup ^
  --add-data "%CD%\styles.qss;." ^
  main.py

if errorlevel 1 (
    echo.
    echo BUILD FAILED!
    exit /b 1
)

set "CONFIG_SOURCE=%PROJECT_DIR%\config\settings.json"
if not exist "%CONFIG_SOURCE%" set "CONFIG_SOURCE=%PROJECT_DIR%\config\settings.example.json"
if not exist "%CONFIG_SOURCE%" (
    echo ERROR: No JSON configuration file found in the config directory.
    exit /b 1
)

if not exist "dist\config" mkdir "dist\config"
copy /Y "%CONFIG_SOURCE%" "dist\config\settings.json" >nul
if errorlevel 1 (
    echo ERROR: Could not copy the JSON configuration next to the executable.
    exit /b 1
)

echo.
echo BUILD SUCCESS!
echo File: dist\OCRTranslator.exe
echo Config: dist\config\settings.json
echo UI and backend are packaged together; models load on first use.

pause
