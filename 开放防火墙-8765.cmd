@echo off
setlocal
title GeoDoctor - open firewall port 8765

rem ============================================================
rem  Adds an inbound rule so a phone on the same Wi-Fi can reach
rem  the GeoDoctor server (TCP 8765).
rem  Requires administrator rights - this script re-launches
rem  itself elevated if needed.
rem ============================================================

net session >nul 2>&1
if errorlevel 1 (
  echo Requesting administrator rights...
  powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
  exit /b
)

echo Adding firewall rule for TCP 8765 ...
netsh advfirewall firewall delete rule name="GeoDoctor 8765" >nul 2>&1
netsh advfirewall firewall add rule name="GeoDoctor 8765" dir=in action=allow protocol=TCP localport=8765 profile=private,domain

echo.
echo Done. Current rules:
netsh advfirewall firewall show rule name="GeoDoctor 8765" | findstr /i "Rule Name Direction Action Enabled Profiles LocalPort"

echo.
echo Now open this on your phone (same Wi-Fi):
echo    http://192.168.3.9:8765
echo.
pause
