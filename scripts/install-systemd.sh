#!/usr/bin/env bash
# Install and enable the WorkBot user systemd unit without root.
# The unit uses the current project root, the selected Python and
# ~/.config/workbot/env. It enables autostart but does not start the daemon.

set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$SCRIPT_DIR/.." && pwd)"
PYTHON="${WORKBOT_PYTHON:-python3}"

usage() {
  cat <<'EOF'
Usage: scripts/install-systemd.sh [--project-root PATH] [--python PATH]

Writes ~/.config/systemd/user/workbot.service, reloads the user manager and
enables the unit. It does not start the daemon and does not require root.
EOF
}

die() {
  printf 'install-systemd: %s\n' "$*" >&2
  exit 1
}

quote_unit_path() {
  local value="$1"
  value="${value//\\/\\\\}"
  value="${value//\"/\\\"}"
  value="${value//%/%%}"
  printf '"%s"' "$value"
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --project-root)
      [ "$#" -ge 2 ] || die "--project-root needs a value."
      PROJECT_ROOT="$2"
      shift 2
      ;;
    --python)
      [ "$#" -ge 2 ] || die "--python needs a value."
      PYTHON="$2"
      shift 2
      ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      usage >&2
      die "Unknown argument: $1"
      ;;
  esac
done

[ -d "$PROJECT_ROOT" ] || die "Project root not found: $PROJECT_ROOT"
PROJECT_ROOT="$(cd -- "$PROJECT_ROOT" && pwd)"

if [ ! -x "$PYTHON" ] || [ -d "$PYTHON" ]; then
  resolved="$(command -v "$PYTHON" 2>/dev/null || true)"
  [ -n "$resolved" ] || die "Python interpreter not found: $PYTHON"
  PYTHON="$resolved"
fi

if [ -z "${HOME:-}" ]; then
  die "HOME is not set."
fi

unit_dir="${HOME}/.config/systemd/user"
unit_file="${unit_dir}/workbot.service"
mkdir -p -- "$unit_dir"

working_directory="$(quote_unit_path "$PROJECT_ROOT")"
exec_start="$(quote_unit_path "$PYTHON") -m workbot daemon"

cat > "$unit_file" <<EOF
[Unit]
Description=WorkBot daemon
After=network-online.target

[Service]
Type=simple
WorkingDirectory=$working_directory
ExecStart=$exec_start
Restart=on-failure
RestartSec=30
EnvironmentFile=-%h/.config/workbot/env

[Install]
WantedBy=default.target
EOF

if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
  systemctl --user daemon-reload
  systemctl --user enable workbot.service
  printf 'Installed and enabled %s. Start it with: systemctl --user start workbot\n' "$unit_file"
else
  printf 'Wrote %s. The systemd user session is not available here; enable it later with:\n' "$unit_file" >&2
  printf '  systemctl --user daemon-reload\n  systemctl --user enable workbot.service\n' >&2
fi
