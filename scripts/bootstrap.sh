#!/usr/bin/env bash
# One-command Linux setup for WorkBot.
#
#   ./scripts/bootstrap.sh
#   ./scripts/bootstrap.sh --check
#
# Interactive mode detects Python 3.11+, runs `workbot init` when config and
# profile are missing, prompts for secrets with hidden input, writes them to
# ~/.config/workbot/env (mode 600), validates the install, and offers backfill
# and systemd autostart. It never installs Python and never starts the daemon.
# --check is non-interactive, writes nothing, and is used by CI.

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
CONFIG="$ROOT/config.toml"
PROFILE="$ROOT/profile.toml"

if [ -z "${HOME:-}" ]; then
  printf 'bootstrap: HOME is not set.\n' >&2
  exit 2
fi
ENV_FILE="${HOME}/.config/workbot/env"

PYTHON=""
PYTHON_VERSION=""
TEMP_ENV_FILE=""

cleanup() {
  if [ -n "$TEMP_ENV_FILE" ]; then
    rm -f -- "$TEMP_ENV_FILE"
  fi
}
trap cleanup EXIT

declare -A UPDATES=()

usage() {
  cat <<'EOF'
Usage: scripts/bootstrap.sh [--check] [--help]

  --check   non-interactive validation (CI): detect Python, verify files and
            run the version command; write nothing
  --help    show this help
EOF
}

die() {
  printf 'bootstrap: %s\n' "$*" >&2
  exit 2
}

detect_python() {
  local explicit="${WORKBOT_PYTHON:-}"
  local candidates=()
  local candidate command probe version executable major minor
  local notes=()

  if [ -n "$explicit" ]; then
    candidates=("$explicit")
  else
    candidates=(python3 python3.13 python3.12 python3.11 python)
  fi

  for candidate in "${candidates[@]}"; do
    if [ -x "$candidate" ] && [ ! -d "$candidate" ]; then
      command="$candidate"
    else
      command="$(command -v "$candidate" 2>/dev/null || true)"
    fi
    if [ -z "$command" ]; then
      notes+=("$candidate not found")
      continue
    fi

    probe="$("$command" -c 'import sys; print("{}.{}|{}".format(sys.version_info[0], sys.version_info[1], sys.executable))' 2>/dev/null || true)"
    if [ -z "$probe" ]; then
      notes+=("$command did not run")
      continue
    fi

    IFS='|' read -r version executable <<< "$probe"
    major="${version%%.*}"
    minor="${version#*.}"
    if ! [[ "$major" =~ ^[0-9]+$ && "$minor" =~ ^[0-9]+$ ]]; then
      notes+=("$command returned an unexpected version")
      continue
    fi
    if [ "$major" -lt 3 ] || { [ "$major" -eq 3 ] && [ "$minor" -lt 11 ]; }; then
      notes+=("$command is Python $version; 3.11+ is required")
      continue
    fi
    if [ -z "$executable" ]; then
      executable="$command"
    fi

    PYTHON="$executable"
    PYTHON_VERSION="$version"
    return 0
  done

  if [ -n "$explicit" ]; then
    die "WORKBOT_PYTHON is not a working Python 3.11+ interpreter: $explicit"
  fi
  local detail=""
  if [ "${#notes[@]}" -gt 0 ]; then
    detail=" Details: $(IFS=';'; printf '%s' "${notes[*]}")"
  fi
  die "Python 3.11+ was not found. Install Python 3.11+ or set WORKBOT_PYTHON to a working python3 executable.$detail"
}

run_workbot() {
  (cd "$ROOT" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" -m workbot "$@")
}

valid_env_name() {
  case "$1" in
    '' | [0-9]* | *[!A-Za-z0-9_]*) return 1 ;;
    *) return 0 ;;
  esac
}

read_existing_value() {
  local name="$1"
  local value=""
  local line

  value="$(printenv "$name" 2>/dev/null || true)"
  if [ -n "$value" ]; then
    printf '%s' "$value"
    return 0
  fi
  if [ ! -f "$ENV_FILE" ]; then
    return 0
  fi
  while IFS= read -r line || [ -n "$line" ]; do
    case "$line" in
      "$name="*)
        printf '%s' "${line#*=}"
        return 0
        ;;
    esac
  done < "$ENV_FILE"
}

update_env_file() {
  local line key
  local -A written=()

  umask 077
  mkdir -p "$(dirname "$ENV_FILE")"
  chmod 700 "$(dirname "$ENV_FILE")" 2>/dev/null || true
  TEMP_ENV_FILE="$(mktemp "${ENV_FILE}.tmp.XXXXXX")"

  if [ -f "$ENV_FILE" ]; then
    while IFS= read -r line || [ -n "$line" ]; do
      if [[ "$line" == *=* ]] && valid_env_name "${line%%=*}"; then
        key="${line%%=*}"
        if [ -n "${UPDATES[$key]+x}" ]; then
          printf '%s=%s\n' "$key" "${UPDATES[$key]}" >> "$TEMP_ENV_FILE"
          written["$key"]=1
        else
          printf '%s\n' "$line" >> "$TEMP_ENV_FILE"
        fi
      else
        printf '%s\n' "$line" >> "$TEMP_ENV_FILE"
      fi
    done < "$ENV_FILE"
  fi

  for key in "${!UPDATES[@]}"; do
    if [ -z "${written[$key]+x}" ]; then
      printf '%s=%s\n' "$key" "${UPDATES[$key]}" >> "$TEMP_ENV_FILE"
    fi
  done

  chmod 600 "$TEMP_ENV_FILE"
  mv -- "$TEMP_ENV_FILE" "$ENV_FILE"
  TEMP_ENV_FILE=""
}

check_required_files() {
  local relative
  for relative in \
    workbot/cli.py \
    scripts/bootstrap_config.py \
    scripts/install-systemd.sh \
    scripts/uninstall-systemd.sh; do
    [ -e "$ROOT/$relative" ] || die "Required file not found: $ROOT/$relative"
  done
}

main() {
  local check=0
  case "${1:-}" in
    --check)
      [ "$#" -eq 1 ] || die "--check does not accept extra arguments."
      check=1
      ;;
    --help|-h)
      usage
      return 0
      ;;
    "")
      ;;
    *)
      usage >&2
      die "Unknown argument: $1"
      ;;
  esac

  detect_python
  check_required_files

  if [ "$check" -eq 1 ]; then
    printf 'Python: %s (%s)\n' "$PYTHON" "$PYTHON_VERSION"
    if ! run_workbot version; then
      die "workbot version failed."
    fi
    printf 'bootstrap check ok\n'
    return 0
  fi

  if [ ! -t 0 ]; then
    die "Interactive setup requires a terminal. Use --check for a non-interactive check."
  fi

  if [ -e "$CONFIG" ] && [ -e "$PROFILE" ]; then
    :
  elif [ -e "$CONFIG" ] || [ -e "$PROFILE" ]; then
    die "Only one of config.toml/profile.toml exists. Fix or remove the partial setup, then rerun bootstrap."
  else
    printf 'Creating config.toml and profile.toml with workbot init...\n'
    if ! (cd "$ROOT" && PYTHONDONTWRITEBYTECODE=1 "$PYTHON" -m workbot init --config "$CONFIG" --profile "$PROFILE"); then
      die "workbot init failed. No secrets were changed."
    fi
    [ -e "$CONFIG" ] && [ -e "$PROFILE" ] || die "workbot init did not create both config.toml and profile.toml."
  fi

  local secret_lines=""
  if ! secret_lines="$("$PYTHON" "$ROOT/scripts/bootstrap_config.py" "$CONFIG" --lines 2>&1)"; then
    die "Could not read the config for secret names: $secret_lines"
  fi

  declare -a names=()
  declare -a requireds=()
  declare -a labels=()
  local name required label
  while IFS=$'\t' read -r name required label; do
    [ -n "$name" ] || continue
    valid_env_name "$name" || die "Invalid environment variable name in config: $name"
    names+=("$name")
    requireds+=("$required")
    labels+=("${label:-}")
  done <<< "$secret_lines"

  local index existing prompt value answer
  local -a sorted_names=()
  for index in "${!names[@]}"; do
    name="${names[$index]}"
    required="${requireds[$index]}"
    label="${labels[$index]}"
    existing="$(read_existing_value "$name")"

    prompt="Enter $name"
    if [ -n "$label" ]; then
      prompt+=" ($label)"
    fi
    if [ -n "$existing" ]; then
      prompt+=" - already set; Enter keeps it"
    elif [ "$required" != "true" ]; then
      prompt+=" - optional; Enter skips"
    fi
    prompt+=": "

    while true; do
      printf '%s' "$prompt" >&2
      if ! IFS= read -r -s value; then
        printf '\n' >&2
        die "No terminal input while reading secrets."
      fi
      printf '\n' >&2
      if [ -z "$value" ]; then
        if [ -n "$existing" ] || [ "$required" != "true" ]; then
          if [ -n "$existing" ]; then
            UPDATES["$name"]="$existing"
          fi
          break
        fi
        printf 'A value is required for %s.\n' "$name" >&2
        continue
      fi
      UPDATES["$name"]="$value"
      break
    done
  done

  UPDATES["WORKBOT_CONFIG"]="$CONFIG"
  UPDATES["WORKBOT_PROFILE"]="$PROFILE"

  printf 'The following variables will be saved to %s (values hidden):\n' "$ENV_FILE"
  mapfile -t sorted_names < <(printf '%s\n' "${!UPDATES[@]}" | sort)
  for name in "${sorted_names[@]}"; do
    printf '  %s\n' "$name"
  done
  printf 'Save these values? [y/N] '
  if ! IFS= read -r answer; then
    die "No terminal input while confirming."
  fi
  case "$answer" in
    y|Y|yes|YES|s|S|sim|SIM)
      ;;
    *)
      printf 'No secrets were saved.\n' >&2
      exit 2
      ;;
  esac

  update_env_file
  printf 'Saved variables to %s (mode 600).\n' "$ENV_FILE"

  if ! run_workbot --config "$CONFIG" --profile "$PROFILE" config-check --imap; then
    die "config-check failed."
  fi
  if ! run_workbot --config "$CONFIG" --profile "$PROFILE" selftest; then
    die "selftest failed. Fix the reported integration and rerun bootstrap."
  fi

  printf 'Mark existing mail as seen now (backfill)? [y/N] '
  IFS= read -r answer || answer=""
  case "$answer" in
    y|Y|yes|YES|s|S|sim|SIM)
      if ! run_workbot --config "$CONFIG" --profile "$PROFILE" backfill; then
        die "backfill failed."
      fi
      ;;
  esac

  printf 'Install systemd autostart at login? [y/N] '
  IFS= read -r answer || answer=""
  case "$answer" in
    y|Y|yes|YES|s|S|sim|SIM)
      if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
        if ! bash "$ROOT/scripts/install-systemd.sh" --project-root "$ROOT" --python "$PYTHON"; then
          printf 'bootstrap: systemd autostart was not installed.\n' >&2
        fi
      else
        printf 'bootstrap: systemd user session is not available; autostart skipped.\n' >&2
      fi
      ;;
  esac

  printf 'Bootstrap complete.\n'
}

main "$@"
