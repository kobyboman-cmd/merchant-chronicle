@echo off
chcp 65001 >nul
set PYTHONUTF8=1
title The Merchant Chronicle
cd /d "%~dp0"

where python >nul 2>&1
if %errorlevel%==0 (
    python play_game.py %*
    goto :done
)

where py >nul 2>&1
if %errorlevel%==0 (
    py -3 play_game.py %*
    goto :done
)

echo.
echo [ERROR] Python 3 was not found on PATH.
echo Please install Python 3 and ensure "Add Python to PATH" is enabled.

:done
echo.
pause
