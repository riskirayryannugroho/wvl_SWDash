#!/bin/sh
# Starts SWDash. The first start installs what it needs into the venv folder.
set -e
cd "$(dirname "$0")"
if [ ! -f venv/installed.txt ]; then
  python3.12 -m venv venv || { echo "Python 3.12 is needed: https://www.python.org/downloads/"; exit 1; }
  venv/bin/python -m pip install -r requirements.txt
  echo done > venv/installed.txt
fi
exec venv/bin/python -m maswapp "$@"
