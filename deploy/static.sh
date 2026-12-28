#!/bin/sh
# The website with a forecast made now, as plain files in frontend/out, for hosts that run no server (Vercel, GitHub Pages).
# Messages, feedback and the officer console need the server. Needs Node 22 or newer and python3; uv brings the right Python.
set -eu
cd "$(dirname "$0")/.."
tmp=$(mktemp -d)

# Address for the previews of shared links
[ -z "${VERCEL_PROJECT_PRODUCTION_URL:-}" ] || export NEXT_PUBLIC_SITE_URL="https://$VERCEL_PROJECT_PRODUCTION_URL"
(cd frontend && npm ci --no-audit --no-fund && npm run build)

if ! command -v uv > /dev/null; then
  python3 -m venv "$tmp/uv"
  "$tmp/uv/bin/pip" install --quiet uv
  PATH="$tmp/uv/bin:$PATH"
fi
uv venv --quiet --python 3.12 "$tmp/python"
uv pip install --quiet --python "$tmp/python/bin/python" -r requirements.txt
# LightGBM needs the OpenMP library, which small build machines may lack
"$tmp/python/bin/python" -c "import lightgbm" 2> /dev/null || dnf install -y -q libgomp

# Ends with an error when there is no forecast. The host then keeps the last good copy online.
"$tmp/python/bin/python" -m backend.daily --no-send --out frontend/out/data
