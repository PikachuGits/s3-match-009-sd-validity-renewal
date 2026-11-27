#!/usr/bin/env bash
# 在本任务目录内、用本任务自己的 .venv 跑测试（工作区规范 §3）。
# 前置：目标库须先 createdb（测试不会自动建库，库名必须含 test）。
set -euo pipefail
cd "$(dirname "$0")/.."

if [[ ! -x .venv/bin/python ]]; then
  echo "missing .venv: python3 -m venv .venv && .venv/bin/pip install -r requirements.txt" >&2
  exit 1
fi

: "${TEST_DATABASE_URL:?TEST_DATABASE_URL is required, e.g. postgresql+psycopg://clawhunt:clawhunt@127.0.0.1:55409/clawhunt_2000_test}"

exec .venv/bin/python -m pytest "$@"