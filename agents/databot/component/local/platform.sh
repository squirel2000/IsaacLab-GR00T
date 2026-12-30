#!/usr/bin/env bash
# The whole platform on this computer, with our checks installed: web page, API, worker, database and file store.
#   platform.sh setup <checkout of data_collection_platform> <new folder>   once; the checkout is only read
#   platform.sh update <checkout of data_collection_platform> <folder>      after a change in curation/; keeps the imported data
#   platform.sh start | stop | status <folder>
# Everything listens on 127.0.0.1 only. Needs docker, node, uv. Runs beside nothing else on ports 5173, 8000, 5432, 9000.
set -euo pipefail
HERE=$(cd "$(dirname "$(readlink -f "$0")")" && pwd)
export PYTHONNOUSERSITE=1 PYTHONPATH=src:.
copy() { tar -C "$1" --exclude=node_modules --exclude=.venv --exclude=__pycache__ -cf - "${@:3}" | tar -C "$2" -xf -; }
usage() { sed -n 2,6p "$0"; exit 1; }
services() { docker compose -f "$HERE/compose.yml" "$@"; }
run() {  # name, folder, command...
  local name=$1 dir=$2; shift 2
  if [[ -f .run/$name.pid ]] && kill -0 "$(cat .run/$name.pid)" 2>/dev/null; then echo "$name already runs"; return; fi
  (cd "$dir" && exec setsid "$@" >"$OLDPWD/.run/$name.log" 2>&1 </dev/null) & echo $! > ".run/$name.pid"
}
store() {
  services up -d 2>&1 | tail -n 1
  until services exec -T postgres pg_isready -q -U dp -d data_platform; do sleep 1; done
}
case ${1:-} in
  setup)
    [[ $# -eq 3 ]] || usage
    [[ -f $2/backend/pyproject.toml ]] || { echo "$2/backend/pyproject.toml: missing, so this is not a checkout of the platform"; exit 1; }
    [[ ! -e $3 ]] || { echo "$3: already exists; choose a new folder"; exit 1; }
    mkdir -p "$3"; copy "$2" "$3" .
    cd "$3"; mkdir .run
    uv venv -q --python 3.12 .env_py
    uv pip install -q --python .env_py/bin/python -r backend/pyproject.toml -r "$HERE/../../requirements-sim.txt"
    .env_py/bin/python "$HERE/../install.py" .
    (umask 077; sed "s/^DP_SEED_PASSWORD=.*/DP_SEED_PASSWORD=$(openssl rand -hex 8)/" .env.example > .env)
    (cd frontend && npx -y pnpm@10 install --frozen-lockfile)
    store
    cd backend; PY=../.env_py/bin/python; PW=$(grep ^DP_SEED_PASSWORD ../.env | cut -d= -f2)
    $PY -c "
import boto3; s = boto3.client('s3', endpoint_url='http://127.0.0.1:9000', aws_access_key_id='minioadmin', aws_secret_access_key='minioadmin', region_name='us-east-1')
'data-platform' in [b['Name'] for b in s.list_buckets()['Buckets']] or s.create_bucket(Bucket='data-platform')"
    $PY -m alembic upgrade head; $PY -m data_platform.cli seed load
    $PY -m data_platform.cli create-user local_tester --password "$PW" --superadmin
    echo "next: $0 start $3" ;;
  update)
    [[ $# -eq 3 && -f $2/backend/pyproject.toml && -d $3/.env_py ]] || usage
    "$0" stop "$3"; copy "$2" "$3" backend
    "$3/.env_py/bin/python" "$HERE/../install.py" "$3"
    "$0" start "$3" ;;
  start)
    cd "${2:?folder}"; PY=$PWD/.env_py/bin/python; store
    run api backend "$PY" -m uvicorn data_platform.main:app --host 127.0.0.1 --port 8000
    run worker backend "$PY" -m data_platform.worker
    run web frontend node node_modules/vite/bin/vite.js --host 127.0.0.1
    until curl -sf http://127.0.0.1:5173/api/data/health >/dev/null; do sleep 1; done
    echo "open http://localhost:5173/data/   user local_tester, password: DP_SEED_PASSWORD in $PWD/.env" ;;
  stop)
    cd "${2:?folder}"
    for p in web worker api; do [[ -f .run/$p.pid ]] && kill -- -"$(cat .run/$p.pid)" 2>/dev/null; rm -f ".run/$p.pid"; done
    services stop 2>&1 | tail -n 1 ;;
  status)
    cd "${2:?folder}"
    for p in api worker web; do [[ -f .run/$p.pid ]] && kill -0 "$(cat .run/$p.pid)" 2>/dev/null && echo "$p runs" || echo "$p stopped"; done
    services ps --format '{{.Name}} {{.Status}}' ;;
  *) usage ;;
esac
