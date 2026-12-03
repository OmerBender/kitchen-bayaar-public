#!/usr/bin/env bash
# Container start: wait for PostgreSQL, apply migrations, seed accounts (+ catalog on an empty
# database), then serve. Any arguments are run instead, e.g.
#   docker compose -f docker-compose.prod.yml run --rm app python -m app.seed --reset-passwords
set -euo pipefail
cd "${APP_DIR:-/app/backend}"

# One-off commands (seed, password reset, shell): run them as given; do not start the server.
if [ "$#" -gt 0 ]; then
  exec "$@"
fi

# --- Proxy trust ---------------------------------------------------------------------------
# Uvicorn rewrites the client address and scheme from X-Forwarded-For / X-Forwarded-Proto only
# when the TCP peer is one of these addresses (Caddy's fixed IP in docker-compose.prod.yml).
# A wildcard would let anyone who reaches the port forge their IP (rate limiting) and the scheme.
TRUSTED="${FORWARDED_ALLOW_IPS:-}"
if [ -z "$TRUSTED" ]; then
  echo "[entrypoint] FORWARDED_ALLOW_IPS is not set (expected Caddy's address); refusing to start" >&2
  exit 64
fi
case ",$TRUSTED," in
  *"*"*) echo "[entrypoint] FORWARDED_ALLOW_IPS must not contain '*'; refusing to start" >&2; exit 64 ;;
esac

echo "[entrypoint] applying database migrations"
for i in $(seq 1 30); do
  if python -m alembic upgrade head; then break; fi
  echo "[entrypoint] database not ready yet ($i/30)"; sleep 2
  [ "$i" = 30 ] && { echo "[entrypoint] giving up"; exit 1; }
done

# Accounts: idempotent, passwords from SEED_* variables. Catalog: loaded only while the products
# table is still empty (first start), so later renames/deactivations in the kitchen UI are never
# undone by a restart. SEED_CATALOG=none skips it entirely.
CATALOG="${SEED_CATALOG:-/app/backend/seed/catalog.json}"
if [ "$CATALOG" != "none" ]; then
  python -m app.seed --catalog "$CATALOG" --catalog-if-empty
else
  python -m app.seed
fi

echo "[entrypoint] starting API + web app on :8000 (trusted proxy: $TRUSTED)"
exec python -m uvicorn app.main:app \
  --host 0.0.0.0 --port 8000 \
  --workers "${WEB_CONCURRENCY:-1}" \
  --proxy-headers --forwarded-allow-ips "$TRUSTED" \
  --no-server-header \
  --log-level "${LOG_LEVEL:-info}" --access-log
