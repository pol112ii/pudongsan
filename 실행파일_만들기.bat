@echo off
REM ==========================================================
REM  Build the standalone program with PyInstaller (Windows)
REM  Result: a single file inside the "dist" folder.
REM ==========================================================
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
cd /d "%~dp0"

set "PYEXE="
py -3 --version >nul 2>&1 && set "PYEXE=py -3"
if not defined PYEXE (python --version >nul 2>&1 && set "PYEXE=python")
if not defined PYEXE (
  echo  [!] Python not found. Install Python 3.9 or newer first.
  pause
  exit /b 1
)

echo  Installing PyInstaller (only needed the first time)...
%PYEXE% -m pip install --upgrade pyinstaller
if errorlevel 1 (
  echo  [!] pip install failed. Check your internet connection.
  pause
  exit /b 1
)

echo  Building, please wait...
%PYEXE% -m PyInstaller --noconfirm cheongyak.spec
if errorlevel 1 (
  echo  [!] Build failed. See the message above.
  pause
  exit /b 1
)

echo.
echo  Done. Open the "dist" folder and double-click the program.
echo  You can copy that single file to any Windows PC.
echo.
explorer "%~dp0dist"
pause
