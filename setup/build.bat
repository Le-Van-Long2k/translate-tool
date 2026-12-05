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
  --onedir ^
  --windowed ^
  --name OCRTranslator ^
  --icon "%UI_DIR%\icons\icon_app.ico" ^
  --distpath "%PROJECT_DIR%\dist" ^
  --specpath "%PROJECT_DIR%\build\spec" ^
  --workpath "%PROJECT_DIR%\build\pyinstaller" ^
  --paths "%PROJECT_DIR%" ^
  --paths "%CD%" ^
  --paths "%UI_DIR%\ui" ^
  --collect-all kernels ^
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

set "CONFIG_SOURCE=%PROJECT_DIR%\config\config.toml"
if not exist "%CONFIG_SOURCE%" set "CONFIG_SOURCE=%PROJECT_DIR%\config\config.example.toml"
if not exist "%CONFIG_SOURCE%" (
    echo ERROR: No TOML configuration file found in the config directory.
    exit /b 1
)

if not exist "%PROJECT_DIR%\dist\OCRTranslator\config" mkdir "%PROJECT_DIR%\dist\OCRTranslator\config"
copy /Y "%CONFIG_SOURCE%" "%PROJECT_DIR%\dist\OCRTranslator\config\config.toml" >nul
if errorlevel 1 (
    echo ERROR: Could not copy the TOML configuration next to the executable.
    exit /b 1
)

echo.
echo BUILD SUCCESS!
echo File: %PROJECT_DIR%\dist\OCRTranslator\OCRTranslator.exe
echo Config: %PROJECT_DIR%\dist\OCRTranslator\config\config.toml
echo TurboOCR-only build. Distribute the entire OCRTranslator directory.

pause
