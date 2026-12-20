#!/usr/bin/env bash
# Disable and remove the WorkBot user systemd unit.

set -euo pipefail

usage() {
  cat <<'EOF'
Usage: scripts/uninstall-systemd.sh

Disables and removes ~/.config/systemd/user/workbot.service. Does not require
root.
EOF
}

if [ "${1:-}" = "--help" ] || [ "${1:-}" = "-h" ]; then
  usage
  exit 0
fi
if [ "$#" -gt 0 ]; then
  usage >&2
  printf 'uninstall-systemd: unknown argument: %s\n' "$1" >&2
  exit 1
fi

if [ -z "${HOME:-}" ]; then
  printf 'uninstall-systemd: HOME is not set.\n' >&2
  exit 1
fi

unit_file="${HOME}/.config/systemd/user/workbot.service"

if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
  systemctl --user disable --now workbot.service >/dev/null 2>&1 || true
  systemctl --user daemon-reload >/dev/null 2>&1 || true
fi

rm -f -- "$unit_file"
printf 'Removed %s.\n' "$unit_file"
