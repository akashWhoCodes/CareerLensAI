#!/usr/bin/env bash
# Copyright (C) 2026 Akash Srikanth
# SPDX-License-Identifier: AGPL-3.0-only

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODE=""
SELECTED_DOCKER_CONTEXT=""
VALIDATE_ONLY=0

usage() {
  cat <<'EOF'
CareerLensAI developer bootstrap

Usage:
  bash scripts/setup.sh --mock
  bash scripts/setup.sh --live [--context NAME] [--validate-only]
  bash scripts/setup.sh --help

With no mode, the script prompts for mock or live mode. Live mode creates
missing environment files from templates, validates configuration, and can
optionally run migrations after explicit confirmation.

Options:
  --mock             Install locked frontend dependencies and start mock mode.
  --live             Prepare and start the existing Docker Compose services.
  --context NAME     Use a Docker context, such as kiri.
  --validate-only    Create missing templates and validate live configuration.
  --help             Show this help.
EOF
}

fail() {
  printf 'Error: %s\n' "$1" >&2
  exit "${2:-1}"
}

info() {
  printf '%s\n' "$1"
}

while (($#)); do
  case "$1" in
    --mock|--live)
      [[ -z "$MODE" ]] || fail 'Choose either --mock or --live.' 2
      MODE="${1#--}"
      ;;
    --context)
      (($# >= 2)) || fail '--context requires a Docker context name.' 2
      SELECTED_DOCKER_CONTEXT="$2"
      shift
      ;;
    --validate-only)
      VALIDATE_ONLY=1
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      fail "Unknown option: $1" 2
      ;;
  esac
  shift
done

if [[ -z "$MODE" ]]; then
  [[ -t 0 ]] || fail 'Choose a mode with --mock or --live.' 2
  printf 'Choose setup mode [mock/live]: '
  read -r MODE
  [[ "$MODE" == mock || "$MODE" == live ]] || fail 'Enter mock or live.' 2
fi

[[ "$MODE" == live || "$VALIDATE_ONLY" == 0 ]] || fail '--validate-only applies only to --live.' 2
[[ -z "$SELECTED_DOCKER_CONTEXT" || "$MODE" == live ]] || fail '--context applies only to --live.' 2
if [[ -n "$SELECTED_DOCKER_CONTEXT" && ! "$SELECTED_DOCKER_CONTEXT" =~ ^[A-Za-z0-9_.-]+$ ]]; then
  fail 'Docker context names may contain only letters, numbers, dots, underscores and hyphens.' 2
fi

cd "$ROOT_DIR"

check_node_and_pnpm() {
  command -v node >/dev/null 2>&1 || fail 'Node.js 20.9 or newer is required. Install it manually, then rerun setup.' 10
  local node_version node_major node_minor
  node_version="$(node -p 'process.versions.node' 2>/dev/null)" || fail 'Could not read the Node.js version.' 10
  IFS=. read -r node_major node_minor _ <<< "$node_version"
  if ((node_major < 20 || (node_major == 20 && node_minor < 9))); then
    fail 'Node.js 20.9 or newer is required.' 10
  fi

  local package_manager pinned_pnpm candidate
  package_manager="$(node -p "require('./package.json').packageManager || ''" 2>/dev/null)" || fail 'Could not read package.json.' 10
  [[ "$package_manager" == pnpm@* ]] || fail 'package.json does not declare a pinned pnpm version.' 10
  pinned_pnpm="${package_manager#pnpm@}"
  pinned_pnpm="${pinned_pnpm%%+*}"
  [[ -n "$pinned_pnpm" ]] || fail 'package.json has an invalid pnpm pin.' 10

  if command -v corepack >/dev/null 2>&1; then
    candidate="$(corepack pnpm --version 2>/dev/null || true)"
    if [[ "$candidate" == "$pinned_pnpm" ]]; then
      PNPM_COMMAND=(corepack pnpm)
      return
    fi
  fi
  if command -v pnpm >/dev/null 2>&1; then
    candidate="$(pnpm --version 2>/dev/null || true)"
    if [[ "$candidate" == "$pinned_pnpm" ]]; then
      PNPM_COMMAND=(pnpm)
      return
    fi
  fi
  fail "Use Corepack or install pnpm $pinned_pnpm; setup does not install system tools." 10
}

run_mock() {
  check_node_and_pnpm
  info 'Installing frontend dependencies from pnpm-lock.yaml...'
  "${PNPM_COMMAND[@]}" install --frozen-lockfile

  local port="${PORT:-3000}" port_number
  [[ "$port" =~ ^[0-9]+$ ]] || fail 'PORT must be an integer from 1 to 65535.' 2
  port_number=$((10#$port))
  ((port_number > 0 && port_number < 65536)) || fail 'PORT must be an integer from 1 to 65535.' 2
  info "Starting the mock workspace at http://localhost:$port (press Ctrl-C to stop)."
  export NEXT_PUBLIC_WORKSPACE_MODE=mock PORT="$port"
  exec "${PNPM_COMMAND[@]}" dev
}

read_env_value() {
  local file="$1" key="$2"
  awk -v target="$key" '
    {
      sub(/\r$/, "")
      line = $0
      sub(/^[[:space:]]*export[[:space:]]+/, "", line)
      if (line ~ /^[[:space:]]*#/ || line !~ /=/) next
      name = line
      sub(/=.*/, "", name)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", name)
      if (name != target) next
      value = line
      sub(/^[^=]*=/, "", value)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", value)
      first = substr(value, 1, 1)
      if (first == "\"" || first == sprintf("%c", 39)) {
        escaped = 0
        for (i = 2; i <= length(value); i++) {
          ch = substr(value, i, 1)
          if (escaped) { escaped = 0; continue }
          if (ch == "\\") { escaped = 1; continue }
          if (ch == first) {
            tail = substr(value, i + 1)
            if (tail ~ /^[[:space:]]*(#.*)?$/) value = substr(value, 2, i - 2)
            break
          }
        }
      } else {
        sub(/[[:space:]]+#.*/, "", value)
        sub(/^#.*/, "", value)
        sub(/[[:space:]]+$/, "", value)
      }
      result = value
      found = 1
    }
    END { if (found) print result }
  ' "$file"
}

is_placeholder() {
  local value
  value="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')"
  [[ -z "$value" || "$value" == *replace-me* || "$value" == *your-* || \
    "$value" == *placeholder* || "$value" == *changeme* || \
    "$value" == *stub* || "$value" == *example* || "$value" == *'<'*'>'* ]]
}

is_local_endpoint() {
  local value
  value="$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')"
  [[ "$value" == *localhost* || "$value" == *127.0.0.1* || \
    "$value" == *0.0.0.0* || "$value" == *::1* ]]
}

validate_file_keys() {
  local file="$1" display="$2" key value invalid=0
  shift 2
  for key in "$@"; do
    value="$(read_env_value "$file" "$key")"
    if is_placeholder "$value"; then
      printf '  - %s (%s)\n' "$key" "$display"
      invalid=1
    elif [[ "$key" == S3_REGION ]] && [[ "$(printf '%s' "$value" | tr '[:upper:]' '[:lower:]')" == local ]]; then
      printf '  - %s (%s): replace the local template region with the Supabase Cloud S3 region\n' "$key" "$display"
      invalid=1
    elif [[ "$key" == *_URL && "$key" != NEXT_PUBLIC_SUPABASE_URL ]] && is_local_endpoint "$value"; then
      printf '  - %s (%s): replace the local template endpoint with your configured Supabase Cloud URL\n' "$key" "$display"
      invalid=1
    elif [[ "$key" == NEXT_PUBLIC_SUPABASE_URL ]] && is_local_endpoint "$value"; then
      printf '  - %s (%s): use your configured Supabase project URL\n' "$key" "$display"
      invalid=1
    fi
  done
  return "$invalid"
}

validate_optional_public_endpoint() {
  local value
  value="$(read_env_value backend/.env S3_PUBLIC_ENDPOINT_URL)"
  [[ -z "$value" ]] && return 0
  if is_placeholder "$value"; then
    printf '  - S3_PUBLIC_ENDPOINT_URL (backend/.env): unset it to use S3_ENDPOINT_URL, or configure a browser-reachable URL\n'
    return 1
  fi
  if is_local_endpoint "$value"; then
    printf '  - S3_PUBLIC_ENDPOINT_URL (backend/.env): remove the stale localhost endpoint or configure a browser-reachable Supabase Cloud URL\n'
    return 1
  fi
  if [[ ! "$value" =~ ^[Hh][Tt][Tt][Pp][Ss]?://[^[:space:]]+$ ]]; then
    printf '  - S3_PUBLIC_ENDPOINT_URL (backend/.env): configure an http:// or https:// endpoint, or leave it unset\n'
    return 1
  fi
  return 0
}

prepare_and_validate_configuration() {
  if [[ ! -f compose.env ]]; then
    cp compose.env.example compose.env || fail 'Could not create compose.env from its template.' 11
    info 'Created compose.env from compose.env.example.'
  fi
  if [[ ! -f backend/.env ]]; then
    cp backend/.env.example backend/.env || fail 'Could not create backend/.env from its template.' 11
    info 'Created backend/.env from backend/.env.example.'
  fi

  local invalid=0
  info 'Checking required configuration (values are never displayed)...'
  validate_file_keys compose.env compose.env \
    NEXT_PUBLIC_SUPABASE_URL NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY || invalid=1
  validate_file_keys backend/.env backend/.env \
    DATABASE_URL MIGRATION_DATABASE_URL AUTH_ISSUER_URL AUTH_JWKS_URL AUTH_AUDIENCE \
    S3_ENDPOINT_URL S3_REGION S3_BUCKET S3_ACCESS_KEY_ID S3_SECRET_ACCESS_KEY \
    OPENAI_API_KEY OPENAI_MODEL || invalid=1
  validate_optional_public_endpoint || invalid=1
  if ((invalid)); then
    cat >&2 <<'EOF'
Configuration is incomplete. Edit the listed keys in those local files using
the values from your existing Supabase Cloud project, private Storage bucket,
and OpenAI account. See docs/development.md for the manual provisioning steps,
then rerun this command. No values were printed.
EOF
    return 1
  fi
}

find_python312() {
  local candidate version
  for candidate in python3.12 python3 python; do
    if ! command -v "$candidate" >/dev/null 2>&1; then
      continue
    fi
    if version="$("$candidate" -c 'import sys; print(".".join(map(str, sys.version_info[:2])))' 2>/dev/null)" && [[ "$version" == 3.12 ]]; then
      PYTHON_COMMAND="$candidate"
      return 0
    fi
  done
  fail 'Python 3.12 is required for database migrations. Install it manually, then rerun setup.' 10
}

docker_compose() {
  if [[ -n "$SELECTED_DOCKER_CONTEXT" ]]; then
    docker --context "$SELECTED_DOCKER_CONTEXT" compose "$@"
  else
    docker compose "$@"
  fi
}

effective_docker_endpoint() {
  local context="${SELECTED_DOCKER_CONTEXT:-${DOCKER_CONTEXT:-}}"
  if [[ -z "$context" && -n "${DOCKER_HOST:-}" ]]; then
    printf '%s\n' "$DOCKER_HOST"
    return
  fi
  if [[ -z "$context" ]]; then
    context="$(docker context show 2>/dev/null)" || return 1
  fi
  docker context inspect "$context" --format '{{.Endpoints.docker.Host}}' 2>/dev/null
}

docker_endpoint_is_local() {
  case "$1" in
    unix://*|npipe://*) return 0 ;;
  esac
  [[ "$1" =~ ^(tcp|http|https)://(localhost|127\.0\.0\.1|\[::1\])(:[0-9]+)?/?$ ]]
}

check_live_prerequisites() {
  command -v docker >/dev/null 2>&1 || fail 'Docker Engine CLI is required. Install Docker Desktop or Docker Engine with Compose manually.' 10
  docker_compose version >/dev/null 2>&1 || fail 'Docker Compose plugin is unavailable for the selected Docker context.' 10
  local server_version
  if ! server_version="$(if [[ -n "$SELECTED_DOCKER_CONTEXT" ]]; then docker --context "$SELECTED_DOCKER_CONTEXT" info --format '{{.ServerVersion}}' 2>/dev/null; else docker info --format '{{.ServerVersion}}' 2>/dev/null; fi)" || [[ -z "$server_version" ]]; then
    fail 'Cannot connect to the Docker Engine. Start it and check the selected Docker context.' 10
  fi
  find_python312
  command -v uv >/dev/null 2>&1 || fail 'uv is required for migrations. Install uv manually, then rerun setup.' 10
  info 'Docker Engine, Compose, Python 3.12 and uv are available.'
}

wait_for_health() {
  local service id state attempt
  for service in backend frontend; do
    id="$(docker_compose --env-file compose.env ps -q "$service" 2>/dev/null || true)"
    [[ -n "$id" ]] || fail "Compose did not create the $service service." 12
    state=""
    for ((attempt = 1; attempt <= 60; attempt++)); do
      if [[ -n "$SELECTED_DOCKER_CONTEXT" ]]; then
        state="$(docker --context "$SELECTED_DOCKER_CONTEXT" inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}missing{{end}}' "$id" 2>/dev/null || true)"
      else
        state="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}missing{{end}}' "$id" 2>/dev/null || true)"
      fi
      [[ "$state" == healthy ]] && break
      [[ "$state" == unhealthy || "$state" == missing ]] && break
      sleep 2
    done
    [[ "$state" == healthy ]] || fail "The $service service did not become healthy (status: ${state:-unknown}). Check its container logs locally." 12
    info "$service: healthy"
  done
}

run_live() {
  prepare_and_validate_configuration || exit 11
  if ((VALIDATE_ONLY)); then
    info 'Live configuration validation passed. Docker and migrations were not run.'
    return
  fi

  check_live_prerequisites
  info 'Installing the locked production backend dependencies for migrations...'
  (cd backend && uv sync --locked --no-dev --inexact --python "$PYTHON_COMMAND") || fail 'Locked backend dependency installation failed. Check that backend/.venv is writable and not in use, then retry.' 12

  printf 'Apply database migrations now using the configured migration role? [y/N] '
  local answer
  answer=''
  if [[ -t 0 ]]; then
    read -r answer || true
  fi
  answer="$(printf '%s' "$answer" | tr '[:upper:]' '[:lower:]')"
  case "$answer" in
    y|yes)
      info 'Applying Alembic migrations...'
      (cd backend && uv run --locked --no-dev --no-sync alembic upgrade head >/dev/null 2>&1) || fail 'Database migrations failed. Check the migration role and configured database, then retry.' 12
      ;;
    *)
      info 'Migrations skipped. The configured database must already have the current schema.'
      ;;
  esac

  info 'Building and starting the existing Compose services...'
  docker_compose --env-file compose.env up --build -d || fail 'Docker Compose could not build or start the services.' 12
  wait_for_health
  info 'Container health checks only confirm HTTP service health; they do not verify database schema or external providers.'

  local endpoint
  if endpoint="$(effective_docker_endpoint)" && docker_endpoint_is_local "$endpoint"; then
    info 'Application is available at http://localhost:3000'
    if [[ "${SELECTED_DOCKER_CONTEXT:-${DOCKER_CONTEXT:-}}" == kiri ]]; then
      info 'Kiri local domain: http://careerlens.kiri.local'
    fi
  else
    info 'Containers are healthy on the selected Docker host. If the endpoint is remote, forward local port 3000 to port 3000 on the Docker host loopback interface to access the application.'
    info 'Local application availability has not been established.'
  fi
  if [[ -n "$SELECTED_DOCKER_CONTEXT" ]]; then
    info "Shutdown: docker --context $SELECTED_DOCKER_CONTEXT compose --env-file compose.env down"
  else
    info 'Shutdown: docker compose --env-file compose.env down'
  fi
}

if [[ "$MODE" == mock ]]; then
  run_mock
else
  run_live
fi
