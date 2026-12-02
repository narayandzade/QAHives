#!/bin/bash
cd "$(dirname "$(readlink -f "$0")")"
source venv/bin/activate
pkill -f "[u]vicorn app.main:app"
sleep 1
nohup uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers --forwarded-allow-ips="*" > uvicorn.log 2>&1 &