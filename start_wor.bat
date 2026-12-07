@echo off
rem Watcher of Realms bot launcher.
rem   start_wor.bat              - window (GUI)
rem   start_wor.bat --console    - text menu in this console
rem   start_wor.bat <arguments>  - run wor_bot.py with these arguments directly
rem                                (example: start_wor.bat --instance Pie64_1)
setlocal
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8

where python >nul 2>nul
if errorlevel 1 goto nopython

if "%~1"=="" goto gui
if /i "%~1"=="--console" goto console

python -I -X utf8 wor_menu.py %*
exit /b %errorlevel%

:gui
where pythonw >nul 2>nul
if errorlevel 1 (
    start "" python -I -X utf8 wor_gui.py
) else (
    start "" pythonw -I -X utf8 wor_gui.py
)
exit /b 0

:console
title Watcher of Realms bot
python -I -X utf8 wor_menu.py
exit /b %errorlevel%

:nopython
echo.
echo [ERROR] Python not found. Install Python 3 from python.org
echo         and tick "Add python.exe to PATH" during setup.
echo.
pause
exit /b 1
