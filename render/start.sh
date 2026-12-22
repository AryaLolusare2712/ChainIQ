#!/bin/sh
set -eu
python /app/render/bootstrap.py
exec uvicorn app.render_main:app --host 0.0.0.0 --port "${PORT:-10000}" --no-proxy-headers
