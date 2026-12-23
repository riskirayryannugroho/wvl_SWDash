@echo off
rem Starts SWDash. It installs nothing: set up the packages once with "uv sync" first, see README.md.
cd /d "%~dp0"
if not exist ".venv\Scripts\swdash.exe" (
  echo SWDash is not set up yet. Open a terminal in this folder, run this command, then start it again:
  echo.
  echo   uv sync --locked --no-dev
  echo.
  echo README.md explains this step and how to install uv.
  pause
  exit /b 1
)
".venv\Scripts\swdash.exe" %*
if errorlevel 1 (
  echo.
  echo SWDash stopped with an error. After an update of SWDash, run "uv sync --locked --no-dev" in this folder first.
  pause
)
