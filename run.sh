#!/bin/sh
# Starts SWDash. It installs nothing: set up the packages once with "uv sync" first, see README.md.
here=$(cd "$(dirname "$0")" && pwd)
app="$here/.venv/bin/swdash"
if [ ! -x "$app" ]; then
  echo "SWDash is not set up yet. Run these two commands, then start it again:"
  echo
  echo "  cd \"$here\""
  echo "  uv sync --locked --no-dev"
  echo
  echo "README.md explains this step and how to install uv."
  exit 1
fi
"$app" "$@"
code=$?
if [ $code -ne 0 ]; then
  echo
  echo "SWDash stopped with an error. After an update of SWDash, run \"uv sync --locked --no-dev\" in $here first."
fi
exit $code
