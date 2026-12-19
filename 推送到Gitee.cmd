@echo off
setlocal
title GeoDoctor - push to Gitee

cd /d "%~dp0"
echo ============================================================
echo   GeoDoctor - push to Gitee
echo ============================================================
echo.
echo   Before running, create an EMPTY repo on gitee.com:
echo     https://gitee.com/projects/new
echo     Repository name:  geodoctor
echo     Do NOT add README / .gitignore / license.
echo.
echo   Then edit the line below if your Gitee account name is
echo   not "Yvonna-hoo".
echo.
set "GITEE_REPO=https://gitee.com/Yvonna-hoo/geodoctor.git"
echo   Target: %GITEE_REPO%
echo.
pause

echo.
echo ============================================================
echo   Step 1/3  configure remote
echo ============================================================
git remote remove gitee >nul 2>&1
git remote add gitee %GITEE_REPO%
git config http.sslBackend openssl
git branch -M main
git remote get-url gitee

echo.
echo ============================================================
echo   Step 2/3  push
echo ============================================================
git push -u gitee main
if errorlevel 1 (
  echo.
  echo   [X] Push failed. Common reasons:
  echo       - repo geodoctor does not exist on gitee yet
  echo       - wrong account name in GITEE_REPO
  echo       - not signed in (a login window should appear)
  echo.
  echo   Copy the red lines above and send them over.
  echo.
  pause
  exit /b 1
)

echo.
echo ============================================================
echo   Step 3/3  verify
echo ============================================================
git status -sb
echo.
echo   [OK] Done. Open: %GITEE_REPO%
echo.
pause
