@echo off
cd /d "%~dp0"
title Dossier
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 dossier.py --uninstall
) else (
  python dossier.py --uninstall
)
pause
