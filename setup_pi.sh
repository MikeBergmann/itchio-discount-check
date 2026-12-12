#!/usr/bin/env bash
# Sets up discount.py on a Raspberry Pi (Raspberry Pi OS / Debian):
# venv + msmtp + wrapper script + cron job (Mon & Thu, 08:00).
# Usage: bash setup_pi.sh   (run as your normal user, not root; needs sudo for apt)
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CRON_SCHEDULE="0 8 * * 1,4"

check_environment() {
  [ -f "$DIR/discount.py" ] || { echo "discount.py not found next to this script." >&2; exit 1; }
  [ "$(id -u)" -ne 0 ] || { echo "Run as a normal user, not root." >&2; exit 1; }
}

ask_config() {
  read -rp  "Send results to (email): " MAIL_TO
  read -rp  "SMTP host [smtp.gmail.com]: " SMTP_HOST
  SMTP_HOST=${SMTP_HOST:-smtp.gmail.com}
  read -rp  "SMTP port [587]: " SMTP_PORT
  SMTP_PORT=${SMTP_PORT:-587}
  read -rp  "SMTP user [$MAIL_TO]: " SMTP_USER
  SMTP_USER=${SMTP_USER:-$MAIL_TO}
  read -rsp "SMTP password (Gmail: app password): " SMTP_PASS
  echo
  read -rsp "itch.io API key: " ITCH_API_KEY
  echo
}

install_packages() {
  echo "Installing packages..."
  sudo apt-get update -qq
  sudo apt-get install -y python3-venv msmtp ca-certificates
}

create_venv() {
  echo "Creating venv..."
  python3 -m venv "$DIR/.venv"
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

# Wrapper that cron calls: runs discount.py and mails the output,
# skipping the mail if nothing is on sale.
write_run_script() {
  cat > "$DIR/run.sh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
set -a; . "$DIR/.env"; set +a

out="$("$DIR/.venv/bin/python" "$DIR/discount.py" 2>>"$DIR/error.log")" || exit 1
case "$out" in Nothing*) exit 0;; esac

{
  printf 'To: %s\nFrom: %s\nSubject: itch.io sales\n' "$MAIL_TO" "$MAIL_FROM"
  printf 'Content-Type: text/plain; charset=UTF-8\n\n%s\n' "$out"
} | msmtp "$MAIL_TO"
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
    "$DIR/run.sh" && echo "Finished. Check your inbox (nothing is sent if there are no sales). Errors: $DIR/error.log"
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
