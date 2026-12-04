#!/bin/bash
cd "$(dirname "$(readlink -f "$0")")" || exit 1
source venv/bin/activate
export PLAYWRIGHT_BROWSERS_PATH=/home/upgradep/.cache/ms-playwright
pkill -f "[u]vicorn app.main:app"
for _ in 1 2 3 4 5 6 7 8 9 10; do
  pgrep -f "[u]vicorn app.main:app" > /dev/null || break
  sleep 1
done
pkill -9 -f "[u]vicorn app.main:app"
nohup uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips="*" > uvicorn.log 2>&1 &