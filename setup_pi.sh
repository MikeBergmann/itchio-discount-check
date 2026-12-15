#!/usr/bin/env bash
# Sets up discount.py on a Raspberry Pi (Raspberry Pi OS / Debian):
# venv + msmtp + wrapper script + cron job (daily, 08:00).
# Usage: bash setup_pi.sh   (run as your normal user, not root; needs sudo for apt)
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CRON_SCHEDULE="0 8 * * *"

check_environment() {
  [ -f "$DIR/discount.py" ] || { echo "discount.py not found next to this script." >&2; exit 1; }
  [ "$(id -u)" -ne 0 ] || { echo "Run as a normal user, not root." >&2; exit 1; }
}

# ask VAR "prompt" default: Enter keeps the default
ask() {
  local v
  read -rp "$2${3:+ [$3]}: " v
  printf -v "$1" %s "${v:-$3}"
}

# Same for secrets: no echo, the default is not displayed
ask_secret() {
  local v
  read -rsp "$2${3:+ (Enter keeps current)}: " v
  echo
  printf -v "$1" %s "${v:-$3}"
}

# Value of a setting from the existing ~/.msmtprc (empty if none)
msmtp_get() { sed -n "s/^$1 //p" "$HOME/.msmtprc" 2>/dev/null | head -n1 || true; }

# Re-runs offer the previous values as defaults instead of wiping them.
ask_config() {
  [ ! -f "$DIR/.env" ] || . "$DIR/.env"  # ITCH_API_KEY, MAIL_TO
  local host port user
  host="$(msmtp_get host)"; port="$(msmtp_get port)"; user="$(msmtp_get user)"

  ask        MAIL_TO       "Send results to (email)" "${MAIL_TO:-}"
  ask        SMTP_HOST     "SMTP host" "${host:-smtp.gmail.com}"
  ask        SMTP_PORT     "SMTP port" "${port:-587}"
  ask        SMTP_USER     "SMTP user" "${user:-$MAIL_TO}"
  ask_secret SMTP_PASS     "SMTP password (Gmail: app password)" "$(msmtp_get password)"
  ask_secret ITCH_API_KEY  "itch.io API key" "${ITCH_API_KEY:-}"

  [ -n "$MAIL_TO" ] && [ -n "$SMTP_PASS" ] && [ -n "$ITCH_API_KEY" ] \
    || { echo "Recipient, SMTP password and API key are required." >&2; exit 1; }
}

install_packages() {
  echo "Installing packages..."
  sudo apt-get update -qq
  sudo apt-get install -y python3-venv msmtp ca-certificates
}

# First interpreter that is Python 3.12+ (override with PYTHON=/path/to/python)
find_python() {
  local c
  for c in "${PYTHON:-}" python3.13 python3.12 python python3; do
    [ -n "$c" ] && command -v "$c" >/dev/null || continue
    if "$c" -c 'import sys; sys.exit(sys.version_info < (3, 12))' 2>/dev/null; then
      command -v "$c"; return
    fi
  done
  echo "discount.py needs Python 3.12+; none found. Install one (e.g. pyenv) or set PYTHON=/path/to/python." >&2
  exit 1
}

create_venv() {
  echo "Creating venv..."
  local py
  py="$(find_python)"
  "$py" -m venv --clear "$DIR/.venv"
  "$DIR/.venv/bin/pip" install -q requests
}

# Limitation: password stored in plain text (chmod 600)
write_msmtp_config() {
  local starttls=on
  [ "$SMTP_PORT" = 465 ] && starttls=off

  cat > "$HOME/.msmtprc" <<EOF
defaults
auth on
tls on
tls_trust_file /etc/ssl/certs/ca-certificates.crt
logfile $HOME/.msmtp.log

account default
host $SMTP_HOST
port $SMTP_PORT
tls_starttls $starttls
from $SMTP_USER
user $SMTP_USER
password $SMTP_PASS
EOF
  chmod 600 "$HOME/.msmtprc"
}

write_env_file() {
  {
    printf 'ITCH_API_KEY=%q\n' "$ITCH_API_KEY"
    printf 'MAIL_TO=%q\n' "$MAIL_TO"
    printf 'MAIL_FROM=%q\n' "$SMTP_USER"
  } > "$DIR/.env"
  chmod 600 "$DIR/.env"
}

# Wrapper that cron calls: runs discount.py --mail (HTML with embedded covers)
# and sends it; discount.py prints nothing if there are no sales or they are
# unchanged since the previous run (--only-changed).
write_run_script() {
  cat > "$DIR/run.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
set -a; . "$DIR/.env"; set +a

tmp="$(mktemp)"; trap 'rm -f "$tmp"' EXIT
"$DIR/.venv/bin/python" "$DIR/discount.py" --mail --only-changed >"$tmp" 2>>"$DIR/error.log" || exit 1
[ -s "$tmp" ] || exit 0
msmtp "$MAIL_TO" <"$tmp"
EOF
  chmod 700 "$DIR/run.sh"
}

install_cron() {
  local others
  others="$(crontab -l 2>/dev/null | grep -vF "$DIR/run.sh" || true)"
  { [ -z "$others" ] || echo "$others"; echo "$CRON_SCHEDULE $DIR/run.sh"; } | crontab -
  echo "Cron entry: $CRON_SCHEDULE $DIR/run.sh"
}

offer_test_run() {
  local answer
  read -rp "Run once now to test (can take a while on the first run)? [y/N] " answer
  if [[ "$answer" =~ ^[Yy]$ ]]; then
    "$DIR/run.sh" && echo "Finished. Check your inbox (nothing is sent if there are no sales or nothing changed). Errors: $DIR/error.log"
  fi
}

main() {
  umask 077  # everything below contains secrets
  check_environment
  ask_config
  install_packages
  create_venv
  write_msmtp_config
  write_env_file
  write_run_script
  install_cron
  echo "Done."
  offer_test_run
}

main "$@"
