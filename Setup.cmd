@echo off
rem Sets up this PC for the radar project. Double-click, or run from a terminal with options, e.g.
rem   Setup.cmd -AdapterName "Ethernet 2"
rem   Setup.cmd -CheckOnly
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup\Setup-RadarPC.ps1" %*
if errorlevel 1 pause
