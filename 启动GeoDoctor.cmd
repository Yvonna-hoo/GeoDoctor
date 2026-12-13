@echo off
setlocal
title GeoDoctor - local server

rem ============================================================
rem  Keys live in keys.local.cmd (git-ignored, never committed).
rem  Copy keys.example.cmd to keys.local.cmd and fill it in.
rem ============================================================
cd /d "%~dp0"

if exist "keys.local.cmd" (
  call "keys.local.cmd"
) else (
  echo.
  echo   [!] keys.local.cmd not found.
  echo       Copy keys.example.cmd to keys.local.cmd and fill in your API key.
  echo       Without it GeoDoctor still runs, but only in rule-only mode.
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
  echo Install Python 3.8+ from https://www.python.org/downloads/
  pause
  exit /b 1
)

netstat -ano | findstr ":8765" | findstr "LISTENING" >nul 2>&1
if not errorlevel 1 (
  echo Port 8765 is already in use - opening the existing instance.
  start "" http://127.0.0.1:8765
  exit /b 0
)

echo ============================================================
echo   GeoDoctor
echo   URL:   http://127.0.0.1:8765
echo   Model: %GEO_LLM_MODEL%  @  %GEO_LLM_BASE_URL%
echo.
echo   The browser opens in about 3 seconds.
echo   Keep this window open. Close it to stop the server.
echo ============================================================
echo.

start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 3; Start-Process 'http://127.0.0.1:8765'"

py -3 -m geodoctor web --port 8765

echo.
echo Server stopped.
pause
