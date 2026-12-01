@echo off
rem ER Fight Timeline - double-click to start (opens in your browser). Close this window to stop it.
rem Drag video clips onto this file to make HTML/CSV reports instead.
cd /d "%~dp0"
if "%~1"=="" (
  "%~dp0python\python.exe" "%~dp0er_hp_timeline.py"
  if errorlevel 1 pause
) else (
  "%~dp0python\python.exe" "%~dp0er_hp_timeline.py" %*
  pause
)
