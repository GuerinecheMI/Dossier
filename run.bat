@echo off
cd /d "%~dp0"
title Dossier
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>nul && set "PY=python"
if not defined PY goto nopython
%PY% dossier.py %*
if errorlevel 1 pause
exit /b

:nopython
echo.
echo Dossier needs Python 3.9 or newer. It's free.
echo.
echo   1. Press a key, and its download page opens.
echo   2. Install it.
echo   3. Double-click this file again.
echo.
pause
start "" https://www.python.org/downloads/
