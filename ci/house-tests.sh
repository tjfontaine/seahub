#!/bin/bash
# Run Seahub tests inside a running seafile-mc container (a scratch instance: never one
# holding real data). The container must run this fork's Seahub (see the overlay in the
# README); this script copies tests/ and pytest.ini in and runs pytest with the
# environment of the running Seahub, so tests talk to the real seaf-server and seafevents.
#
#   SEAFILE_CONTAINER=<name> ci/house-tests.sh [pytest args]   (default: the house tests)
#
# The database user needs rights on test_<seahub db> (Django creates it); see the CI
# workflow for the grant.
set -euo pipefail
ctr=${SEAFILE_CONTAINER:?set SEAFILE_CONTAINER}
docker=${DOCKER:-docker}
here=$(cd "$(dirname "$0")/.." && pwd)
v=/opt/seafile/seafile-server-13.0.32
$docker exec "$ctr" rm -rf "$v/seahub/tests"
tar -C "$here" -cf - tests pytest.ini | $docker exec -i "$ctr" tar -C "$v/seahub" -xf -
args=("$@")
[ ${#args[@]} -gt 0 ] || args=(tests/api/endpoints/test_file_id.py tests/seahub/oauth)
# upstream's live-server API tests (tests/api/test_*.py) log in with these accounts
pass=()
for k in SEAHUB_TEST_USERNAME SEAHUB_TEST_PASSWORD SEAHUB_TEST_ADMIN_USERNAME SEAHUB_TEST_ADMIN_PASSWORD; do
  [ -n "${!k:-}" ] && pass+=(-e "$k=${!k}")
done
$docker exec -i "${pass[@]}" "$ctr" bash -s -- "${args[@]}" <<'IN'
set -e
v=/opt/seafile/seafile-server-13.0.32
[ -f /tmp/pydeps/.ok-1 ] || { pip3 install -q --disable-pip-version-check --root-user-action=ignore \
  --target /tmp/pydeps "pytest==7.4.4" "pytest-django==4.9.*" "exam==0.10.*" "mock==5.*" && touch /tmp/pydeps/.ok-1; }
pid=$(pgrep -f 'gunicorn' | head -1)
cd "$v/seahub"
exec python3 - "$pid" "$@" <<'PY'
import os, sys
pid, args = sys.argv[1], sys.argv[2:]
env = dict(kv.split('=', 1) for kv in open('/proc/%s/environ' % pid).read().split('\0') if '=' in kv)
env['PYTHONPATH'] = '/tmp/pydeps:' + env.get('PYTHONPATH', '')
env.update({k: v for k, v in os.environ.items() if k.startswith('SEAHUB_TEST_')})
env['DJANGO_SETTINGS_MODULE'] = 'seahub.test_settings'
env['PYTHONDONTWRITEBYTECODE'] = '1'
os.execvpe('python3', ['python3', '-m', 'pytest', '-p', 'no:cacheprovider', '-q'] + args, env)
PY
IN
