#!/bin/sh
set -e

if [ -n "$POSTGRES_HOST" ] && [ -n "$POSTGRES_DB" ]; then
  echo "Waiting for PostgreSQL at $POSTGRES_HOST:${POSTGRES_PORT:-5435}..."
  python -c "
import os, socket, time
host = os.environ['POSTGRES_HOST']
port = int(os.environ.get('POSTGRES_PORT', '5435'))
for _ in range(30):
    try:
        with socket.create_connection((host, port), timeout=1):
            break
    except OSError:
        time.sleep(1)
else:
    raise SystemExit('PostgreSQL did not become ready in time')
"
fi

python manage.py migrate --noinput
python manage.py collectstatic --noinput

exec "$@"
