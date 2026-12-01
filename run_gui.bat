@echo off
rem Starts the local web GUI and opens it in your browser. Close this window to stop it.
cd /d "%~dp0"
set PY=python
where py >nul 2>nul
if not errorlevel 1 set PY=py
%PY% er_hp_timeline.py --gui
pause
