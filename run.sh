#!/bin/sh
# Starts SWDash. uv installs Python and the libraries on the first start and keeps them up to date.
here=$(cd "$(dirname "$0")" && pwd)
if ! command -v uv >/dev/null 2>&1; then
  echo "uv was not found. Install it as shown on https://docs.astral.sh/uv/getting-started/installation/ and try again."
  exit 1
fi
exec uv run --project "$here" --locked --no-dev swdash "$@"
