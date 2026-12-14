#!/usr/bin/env bash
# Provision a disabled-by-default NetworkManager recovery AP without exposing its PSK in argv.
set -Eeuo pipefail
(( EUID == 0 )) || { echo "Run as root" >&2; exit 1; }
PROFILE=Universal-LED-Setup
SECRET_DIR=/etc/uls/secrets
SECRET_FILE="$SECRET_DIR/hotspot-password"
[[ ! -L "$SECRET_DIR" ]] || { echo "Unsafe recovery secret directory" >&2; exit 1; }
install -d -o root -g root -m 0700 "$SECRET_DIR"
[[ ! -L "$SECRET_FILE" ]] || { echo "Unsafe recovery secret file" >&2; exit 1; }
if [[ -e "$SECRET_FILE" && ! -f "$SECRET_FILE" ]]; then
  echo "Invalid recovery secret file" >&2; exit 1
fi
umask 077
# Serialize with dashboard changes and the recovery timer.
exec 8<>/run/uls-wifi-control.lock
flock -w 90 8 || { echo "Wi-Fi control busy" >&2; exit 1; }
if [[ -f "$SECRET_FILE" ]]; then
  chown -h root:root "$SECRET_FILE"
  chmod 0600 "$SECRET_FILE"
fi
# Read the profile before selecting a fallback. A failed query is never
# evidence that a customized password or profile is missing.
python3 -I - "$SECRET_FILE" "$PROFILE" <<'PY'
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, '/usr/local/libexec/universal-led-wifi-python')
from universal_led.wifi_privileged_bridge import store_recovery_password

secret = Path(sys.argv[1])
profile = sys.argv[2]

def nm(*args, data=None):
    result = subprocess.run(['nmcli', '--escape', 'no', *args], input=data,
                            capture_output=True, text=True, timeout=30)
    if result.returncode:
        sys.exit('NetworkManager recovery profile operation failed')
    return result.stdout.removesuffix('\n')

def current():
    return nm('--show-secrets', '-g', '802-11-wireless-security.psk',
              'connection', 'show', 'id', profile)

count = nm('-g', 'NAME', 'connection', 'show').splitlines().count(profile)
if count > 1:
    sys.exit('Ambiguous recovery hotspot profiles')
if count:
    if nm('-g', '802-11-wireless.mode', 'connection', 'show', 'id', profile) != 'ap':
        sys.exit('Refusing to overwrite a non-AP profile')
    password = current()
else:
    password = ''

if not password:
    password = secret.read_text().removesuffix('\n') if secret.exists() else ''
    password = password or 'ULS-Setup'
    if not (8 <= len(password) <= 63 and password.isascii() and
            password.isprintable() and password == password.strip()):
        sys.exit('Invalid recovery secret. Check locally before retrying.')
    if not count:
        nm('connection', 'add', 'type', 'wifi', 'ifname', '*', 'con-name', profile,
           'ssid', profile, '802-11-wireless.mode', 'ap', 'ipv4.method', 'shared',
           'ipv6.method', 'disabled', 'connection.autoconnect', 'no',
           'wifi-sec.key-mgmt', 'wpa-psk')
    else:
        nm('connection', 'modify', 'id', profile, '802-11-wireless.ssid', profile,
           'ipv4.method', 'shared', 'connection.autoconnect', 'no',
           'wifi-sec.key-mgmt', 'wpa-psk')
    nm('connection', 'edit', 'id', profile,
       data='set wifi-sec.psk ' + password + '\nsave persistent\nquit\n')
    if current() != password:
        sys.exit('Recovery hotspot password verification failed')
else:
    print('Existing recovery hotspot profile preserved.')

# Keep a private fallback for a later interrupted profile repair.
store_recovery_password(password, secret.parent)
if password == 'ULS-Setup':
    print('Warning: change the default recovery password in Wi-Fi & Hotspot.')
PY
