@echo off
setlocal
title GeoDoctor - phone / LAN server

rem ============================================================
rem  Same as the desktop launcher, but binds 0.0.0.0 so a phone
rem  on the same Wi-Fi can open it.
rem  Keys live in keys.local.cmd (git-ignored).
rem ============================================================
cd /d "%~dp0"

if exist "keys.local.cmd" (
  call "keys.local.cmd"
) else (
  echo.
  echo   [!] keys.local.cmd not found - running in rule-only mode.
  echo       Copy keys.example.cmd to keys.local.cmd and fill in your API key.
  echo.
)

if not exist "geodoctor" (
  echo ERROR: geodoctor package not found in %~dp0
  pause
  exit /b 1
)

where py >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python launcher "py" was not found.
  pause
  exit /b 1
)

echo ============================================================
echo   GeoDoctor - LAN mode
echo   This PC :  http://127.0.0.1:8765
echo   Phone   :  see the address printed below (same Wi-Fi)
echo.
echo   If Windows Firewall asks, allow "Private networks".
echo   Keep this window open. Close it to stop the server.
echo ============================================================
echo.

start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:8765'"

py -3 -m geodoctor web --host 0.0.0.0 --port 8765

echo.
echo Server stopped.
pause
