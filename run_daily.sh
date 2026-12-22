#!/usr/bin/env bash
# Linux equivalent of generate_daily_report.bat
set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
export PATH="/home/box/.local/bin:$PATH"
mkdir -p reports
source .venv/bin/activate
python automated_report.py >> reports/scheduler.log 2>&1
