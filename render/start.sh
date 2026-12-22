#!/bin/sh
set -eu
alembic -c alembic.ini upgrade head
for report in /app/ml/saved_models/delay-1101d1c5e453a98d.json \
  /app/ml/saved_models/demand-*.json \
  /app/ml/saved_models/supplier-risk-2d831e226b0d7907.json; do
  python /app/ml/register_delay.py "$report"
done
exec uvicorn app.render_main:app --host 0.0.0.0 --port "${PORT:-10000}" --no-proxy-headers
