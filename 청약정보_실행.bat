@echo off
REM ==========================================================
REM  Cheongyak Note - double-click launcher (Windows)
REM  Messages here are ASCII on purpose: cmd.exe mangles
REM  non-ASCII text inside .bat files. All Korean text is
REM  printed by the Python program itself.
REM ==========================================================
chcp 65001 >nul 2>&1
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1
cd /d "%~dp0"

set "PYEXE="
py -3 --version >nul 2>&1 && set "PYEXE=py -3"
if not defined PYEXE (python --version >nul 2>&1 && set "PYEXE=python")
if not defined PYEXE (python3 --version >nul 2>&1 && set "PYEXE=python3")

if not defined PYEXE (
  echo.
  echo  [!] Python was not found on this PC.
  echo.
  echo      Cheongyak Note needs Python 3.9 or newer.
  echo      The download page will now open in your browser.
  echo      During install, TICK "Add python.exe to PATH".
  echo.
  start "" "https://www.python.org/downloads/windows/"
  pause
  exit /b 1
)

%PYEXE% -m cheongyak %*
if errorlevel 1 (
  echo.
  echo  [!] Something went wrong. See the message above.
  pause
)
