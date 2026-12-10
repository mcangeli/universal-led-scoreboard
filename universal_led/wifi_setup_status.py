"""Root-only recovery hotspot snapshot, separate from the public board frames."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
import ipaddress
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from .wifi_diagnostics import _split_nmcli

AP = 'Universal-LED-Setup'
STATUS = Path('/run/uls-wifi-display/status.json')
MAX_AGE = 30


@dataclass(frozen=True)
class SetupStatus:
    ssid: str
    password: str = field(repr=False)
    address: str
    observed_at: float


def probe(*, run=subprocess.run, clock=time.monotonic, include_password=True):
    """Read only the dedicated active AP, never a saved client credential.

    Browser diagnostics call with include_password=False and never request
    NetworkManager secrets or open the private snapshot.
    """
    def nm(*args):
        try:
            result = run(['nmcli', '--terse', *args],
                         capture_output=True, text=True, timeout=4, check=False,
                         env={**os.environ, 'LC_ALL': 'C'})
            return result.stdout.rstrip('\n') if result.returncode == 0 else None
        except (OSError, subprocess.SubprocessError):
            return None

    def active():
        # UUID and type are unambiguous; use escaped rows for connection names.
        rows = nm('--escape', 'yes', '-f', 'NAME,UUID,TYPE,DEVICE', 'connection', 'show', '--active')
        if rows is None:
            return None
        for line in rows.splitlines():
            parts = _split_nmcli(line)
            if len(parts) == 4 and parts[0] == AP and parts[2] in ('wifi', '802-11-wireless') and parts[3] not in ('', '--'):
                return parts[1], parts[3]
        return None

    selected = active()
    if selected is None:
        return None
    uuid, device = selected
    by_uuid = ('connection', 'show', 'uuid', uuid)
    if nm('--escape', 'no', '-g', '802-11-wireless.mode', *by_uuid) != 'ap':
        return None
    ssid = nm('--escape', 'no', '-g', '802-11-wireless.ssid', *by_uuid)
    addresses = nm('--escape', 'no', '-g', 'IP4.ADDRESS', 'device', 'show', device)
    if not ssid or not 1 <= len(ssid) <= 32 or not ssid.isascii() or not ssid.isprintable() or not addresses:
        return None
    try:
        address = str(ipaddress.IPv4Interface(addresses.splitlines()[0]).ip)
    except ValueError:
        return None
    password = ''
    if include_password:
        password = nm('--escape', 'no', '--show-secrets', '-g', '802-11-wireless-security.psk', *by_uuid)
        if password is None or not 8 <= len(password) <= 63 or not password.isascii() or not password.isprintable():
            password = ''
    # A Wi-Fi switch during the probe must not leave credentials on the screen.
    if active() != selected:
        return None
    return SetupStatus(ssid, password, address, clock())


def publish(status, *, path=STATUS):
    """The installer creates a root:daemon 0750 runtime directory.

    The RGB matrix driver can drop privileges to daemon. No web/uls access.
    """
    if status is None:
        path.unlink(missing_ok=True)
        return
    fd, name = tempfile.mkstemp(dir=path.parent, prefix='.status-')
    try:
        with os.fdopen(fd, 'w') as handle:
            json.dump(asdict(status), handle)
            os.fchown(handle.fileno(), 0, path.parent.stat().st_gid)
            os.fchmod(handle.fileno(), 0o640)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def read_status(*, path=STATUS, clock=time.monotonic):
    try:
        data = json.loads(path.read_text())
        status = SetupStatus(**data)
        if not 0 <= clock() - status.observed_at <= MAX_AGE:
            return None
        if not (0 < len(status.ssid) <= 32 and status.ssid.isascii() and status.ssid.isprintable()
                and (not status.password or 8 <= len(status.password) <= 63)
                and status.password.isascii() and status.password.isprintable()):
            return None
        ipaddress.IPv4Address(status.address)
        return status
    except (ValueError, TypeError, OSError, AttributeError):
        return None


def main():
    if os.geteuid() != 0:
        raise PermissionError('Root required')
    publish(probe())


if __name__ == '__main__':
    main()
