#!/bin/sh
set -e

DB_URL="${DATABASE_URL:-}"
if [ -z "$DB_URL" ]; then
  echo "Falta DATABASE_URL"
  exit 1
fi

python3 - <<'PY'
import os
from urllib.parse import urlparse

raw = os.environ["DATABASE_URL"].strip()
parsed = urlparse(raw)

host = parsed.hostname or "localhost"
port = parsed.port or 5432
user = parsed.username or "odoo"
password = parsed.password or ""
dbname = (parsed.path or "/postgres").lstrip("/")

with open("/tmp/odoo_db.env", "w", encoding="utf-8") as f:
    f.write(f"export DB_HOST={host!r}\n")
    f.write(f"export DB_PORT={port!r}\n")
    f.write(f"export DB_USER={user!r}\n")
    f.write(f"export DB_PASSWORD={password!r}\n")
    f.write(f"export DB_NAME={dbname!r}\n")
PY

. /tmp/odoo_db.env

exec odoo \
  --addons-path=/usr/lib/python3/dist-packages/odoo/addons,/mnt/extra-addons \
  --db_host="$DB_HOST" \
  --db_port="$DB_PORT" \
  --db_user="$DB_USER" \
  --db_password="$DB_PASSWORD" \
  -d "$DB_NAME" \
  -u licoreria_admin_panel,licoreria_storefront \
  --proxy-mode \
  --http-port=8069
