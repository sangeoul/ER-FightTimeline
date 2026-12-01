@echo off
rem Drag and drop one or more clips onto this file (no clips = opens the GUI).
cd /d "%~dp0"
set PY=python
where py >nul 2>nul
if not errorlevel 1 set PY=py
%PY% er_hp_timeline.py %*
pause
