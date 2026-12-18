echo off

if not exist %~dp0venv\ (
    echo "Please run setup.bat first"
    pause
    exit 1
) 

call venv\Scripts\activate.bat

:: verify that the venv is activated
if "%VIRTUAL_ENV%" == "" (
    echo "ERROR: virtual environment is not activated"
    pause
    exit 1
 )

:: Run the GUI through the crash-safe update guard
if exist %~dp0update_guard.py (
    python.exe %~dp0\update_guard.py --launch
) else (
    python.exe %~dp0\GuiApp\main.py
)
