@echo off
rem Starts SWDash. uv installs Python and the libraries on the first start and keeps them up to date.
cd /d "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
  echo uv was not found. Install it with this command, then open a new window and try again:
  echo.
  echo   winget install --id=astral-sh.uv -e
  echo.
  pause
  exit /b 1
)
uv run --locked --no-dev swdash %*
if errorlevel 1 pause
