#!/usr/bin/env bash
# 在一次性临时库上做 downgrade base -> upgrade head -> alembic check，零漂移即通过。
set -euo pipefail
cd "$(dirname "$0")/.."

: "${DATABASE_URL:?DATABASE_URL is required}"

TEMP_DB="clawhunt_2000_migcheck_$RANDOM"

url_with_db() {
  .venv/bin/python -c '
import sys
from sqlalchemy.engine import make_url
print(make_url(sys.argv[1]).set(database=sys.argv[2]).render_as_string(hide_password=False))
' "$DATABASE_URL" "$1"
}

admin_sql() {
  .venv/bin/python -c '
import sys
from sqlalchemy import create_engine, text
eng = create_engine(sys.argv[1], isolation_level="AUTOCOMMIT")
with eng.connect() as c:
    c.execute(text(sys.argv[2]))
' "$(url_with_db postgres)" "$1"
}

admin_sql "CREATE DATABASE \"$TEMP_DB\""
trap 'admin_sql "DROP DATABASE IF EXISTS \"$TEMP_DB\" WITH (FORCE)"' EXIT

TEMP_URL="$(url_with_db "$TEMP_DB")"
DATABASE_URL="$TEMP_URL" .venv/bin/alembic upgrade head
DATABASE_URL="$TEMP_URL" .venv/bin/alembic downgrade base
DATABASE_URL="$TEMP_URL" .venv/bin/alembic upgrade head
DATABASE_URL="$TEMP_URL" .venv/bin/alembic check
echo "migration roundtrip + check: OK"