@echo off
setlocal
chcp 65001 > nul

echo =================================
echo     BUILD OCR TRANSLATOR
echo =================================

cd /d "%~dp0"
if errorlevel 1 (
    echo ERROR: Cannot switch to the UI directory.
    exit /b 1
)

set "PYTHON=python"
if exist "venv\Scripts\python.exe" set "PYTHON=%~dp0venv\Scripts\python.exe"

"%PYTHON%" -m PyInstaller --version > nul 2>&1
if errorlevel 1 (
    echo ERROR: PyInstaller is not installed for "%PYTHON%".
    echo Install the UI requirements and PyInstaller, then run this script again.
    exit /b 1
)

"%PYTHON%" -m PyInstaller ^
  --noconfirm ^
  --clean ^
  --onefile ^
  --windowed ^
  --name OCRTranslator ^
  --specpath build\spec ^
  --workpath build\pyinstaller ^
  --paths "%CD%\ui" ^
  --collect-all PySide6 ^
  --collect-all shiboken6 ^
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

echo.
echo BUILD SUCCESS!
echo File: dist\OCRTranslator.exe
echo Start the backend separately before using translation modes.

pause
