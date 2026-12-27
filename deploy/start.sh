#!/bin/sh
# First program of the container. Data volumes belong to root on many hosts: hand the folder over, then work as an ordinary user.
set -e
[ $# -gt 0 ] || set -- uvicorn backend.main:app --host 0.0.0.0 --port "${PORT:-8000}"
if [ "$(id -u)" = 0 ]; then
  mkdir -p "$VARSHA_RUNTIME_DIR" "$VARSHA_CACHE_DIR"
  chown -R varsha "$VARSHA_RUNTIME_DIR" "$VARSHA_CACHE_DIR"
  exec setpriv --reuid=varsha --regid=varsha --init-groups "$@"
fi
exec "$@"
