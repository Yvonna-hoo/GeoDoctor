@echo off
setlocal
title GeoDoctor - push to GitHub

cd /d "%~dp0"
echo ============================================================
echo   Step 1/4  configure remote
echo ============================================================
git remote remove origin >nul 2>&1
git remote add origin https://github.com/Yvonna-hoo/GeoDoctor.git
git config http.sslBackend openssl
git branch -M main
echo   remote:
git remote get-url origin

echo.
echo ============================================================
echo   Step 2/4  test connection to github.com  (informational, non-fatal)
echo ============================================================
git ls-remote origin >nul 2>&1
if errorlevel 1 (
  echo   [!] Pre-check failed - network hiccup or repo missing.
  echo       Continuing anyway; the push below will print the real error.
  echo.
) else (
  echo   [OK] connection ok
)
echo   [OK] connection ok

echo.
echo ============================================================
echo   Step 3/4  push
echo ============================================================
git push -u origin main --tags
if errorlevel 1 (
  echo.
  echo   [X] Push failed. Copy the red lines above and send them over.
  echo.
  pause
  exit /b 1
)

echo.
echo ============================================================
echo   Step 4/4  verify
echo ============================================================
git status -sb
echo.
echo   [OK] Done. Open: https://github.com/Yvonna-hoo/GeoDoctor
echo.
pause
