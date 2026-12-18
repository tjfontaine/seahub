#!/bin/bash
# Bring up a throwaway Seafile built from this fork (and the seafevents fork) and run tests
# against it. Used by .github/workflows/house-tests.yml; runs the same way on any Docker host.
#
#   ci/stack.sh up        build the image (SEAFEVENTS_COMMIT required), start, wait, set up
#   ci/stack.sh test ...  ci/house-tests.sh with the test accounts (args: pytest args)
#   ci/stack.sh down      stop and remove everything, volumes included
#
#   SEAHUB_COMMIT      full commit of this fork to build (default: HEAD)
#   SEAFEVENTS_COMMIT  full commit of the seafevents fork
#   SEAHUB_REPO / SEAFEVENTS_REPO  sources for ci/make-overlay.sh (git URLs or local clones)
#   DOCKER             docker command (default: docker)
#   CI_PORT            host port on 127.0.0.1 (default: 8000)
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
docker=${DOCKER:-docker}
compose() { $docker compose --env-file "$here/.env" -f "$here/compose.yaml" "$@"; }
ctr=seafile-ci-seafile-1
case "${1:-}" in
up)
  umask 077
  if [ ! -f "$here/.env" ]; then
    r() { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
    { echo "SEAFILE_MYSQL_ROOT_PASSWORD=$(r)"; echo "SEAFILE_MYSQL_DB_PASSWORD=$(r)"
      echo "SEAFILE_REDIS_PASSWORD=$(r)"; echo "SEAFILE_ADMIN_PASSWORD=$(r)"
      echo "SEAFILE_JWT_PRIVATE_KEY=$(r)$(r)"; echo "SEAHUB_TEST_PASSWORD=$(r)"
      echo "SEAHUB_TEST_ADMIN_PASSWORD=$(r)"; } > "$here/.env"
  fi
  # compose reads CI_PORT from the env file too (sudo docker does not pass the environment)
  sed -i '/^CI_PORT=/d' "$here/.env"; echo "CI_PORT=${CI_PORT:-8000}" >> "$here/.env"
  sh_commit=${SEAHUB_COMMIT:-$(git -C "$here/.." rev-parse HEAD)}
  sum=$(bash "$here/make-overlay.sh" "$sh_commit" "${SEAFEVENTS_COMMIT:?}" "$here/image/overlay")
  cat "$here/image/overlay/SOURCE"
  $docker build -q --build-arg OVERLAY_SHA256="$sum" -t seafile-fork:ci "$here/image"
  compose up -d
  for i in $(seq 1 90); do
    curl -sf http://127.0.0.1:${CI_PORT:-8000}/api2/server-info/ | grep -q '"file-id"' && break
    [ "$i" = 90 ] && { compose logs --tail 200 seafile; echo "seafile did not come up" >&2; exit 1; }
    sleep 5
  done
  curl -s http://127.0.0.1:${CI_PORT:-8000}/api2/server-info/; echo
  set -a; . "$here/.env"; set +a
  # Django's test runner creates test_seahub_db
  $docker exec -e MYSQL_PWD="$SEAFILE_MYSQL_ROOT_PASSWORD" seafile-ci-db-1 mariadb -uroot \
    -e "GRANT ALL PRIVILEGES ON test_seahub_db.* TO 'seafile'@'%'; FLUSH PRIVILEGES;"
  # accounts for upstream's live-server API tests
  $docker exec -i -e U="$SEAHUB_TEST_PASSWORD" -e A="$SEAHUB_TEST_ADMIN_PASSWORD" "$ctr" bash -s <<'IN'
set -e
pid=$(pgrep -f gunicorn | head -1)
cd /opt/seafile/seafile-server-13.0.32/seahub
env $(tr '\0' '\n' </proc/$pid/environ | grep -E '^(PYTHONPATH|SEAFILE_|CCNET|SEAHUB_DIR|DJANGO)') U="$U" A="$A" python3 -c '
import os
from seaserv import ccnet_api
ccnet_api.add_emailuser("test@example.com", os.environ["U"], 0, 1)
ccnet_api.add_emailuser("test-admin@example.com", os.environ["A"], 1, 1)
'
IN
  ;;
test)
  shift
  set -a; . "$here/.env"; set +a
  export SEAHUB_TEST_USERNAME=test@example.com SEAHUB_TEST_ADMIN_USERNAME=test-admin@example.com
  SEAFILE_CONTAINER=$ctr DOCKER="$docker" bash "$here/house-tests.sh" "$@"
  ;;
down)
  compose down -v --remove-orphans
  rm -f "$here/.env"; rm -rf "$here/image/overlay"
  ;;
*) echo "usage: $0 up|test|down" >&2; exit 2 ;;
esac
