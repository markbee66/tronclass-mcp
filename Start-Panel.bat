@echo off
rem Launch the same assistant without opening a browser tab.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Start-App.ps1" -PanelOnly
if errorlevel 1 pause
