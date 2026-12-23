@echo off
rem Starts SWDash. The first start installs what it needs into the venv folder.
cd /d "%~dp0"
if exist venv\installed.txt goto start
py -3.12 -m venv venv
if errorlevel 1 (
  echo Python 3.12 was not found. Install it from https://www.python.org/downloads/ and try again.
  pause
  exit /b 1
)
venv\Scripts\python -m pip install -r requirements.txt
if errorlevel 1 (
  echo The installation failed. See the messages above.
  pause
  exit /b 1
)
echo done> venv\installed.txt
:start
venv\Scripts\python -m maswapp %*
if errorlevel 1 pause
