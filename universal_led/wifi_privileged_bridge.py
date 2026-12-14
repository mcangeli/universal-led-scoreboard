#!/usr/bin/env python3
"""Narrow privileged NetworkManager bridge. JSON via stdin; never argv secrets."""
import ipaddress
import json
import os
import re
import secrets
import subprocess
import sys

UUID = re.compile(r'^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$')
IFACE = re.compile(r'^wl[a-zA-Z0-9_.-]{1,30}$')
TOKEN = re.compile(r'^[0-9a-f]{32}$')


def command(args, timeout=55, input=None):
    return subprocess.run(args, input=input, text=True, capture_output=True,
                          timeout=timeout, check=False)


def store_recovery_password(password, directory='/etc/uls/secrets'):
    """Replace the fallback inside a pinned private directory, never via a link."""
    folder = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(folder)
        if info.st_uid != 0 or info.st_mode & 0o077:
            raise PermissionError('Unsafe recovery directory')
        name = '.hotspot-' + secrets.token_hex(12)
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600, dir_fd=folder)
        try:
            with os.fdopen(fd, 'w') as stream:
                stream.write(password + '\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, 'hotspot-password', src_dir_fd=folder, dst_dir_fd=folder)
        except BaseException:
            os.unlink(name, dir_fd=folder)
            raise
    finally:
        os.close(folder)


def execute(data, *, run=command):
    if os.geteuid() != 0:
        raise PermissionError('Root required')
    if not isinstance(data, dict):
        raise ValueError('JSON object required')
    action = data.get('action')
    if action not in ('connect_saved', 'connect_new', 'confirm', 'hotspot', 'hotspot_password', 'hotspot_view', 'hotspot_status', 'hotspot_reset'):
        raise ValueError('Unsupported action')
    if action == 'confirm':
        if set(data) != {'action', 'token'} or not isinstance(data['token'], str) or not TOKEN.fullmatch(data['token']):
            raise ValueError('Invalid confirmation')
        from universal_led.wifi_recovery_confirmation import confirm_recovery
        from universal_led.wifi_recovery_scheduler import STATE_DIR
        from universal_led.wifi_recovery import secure_open_state
        path = STATE_DIR / (data['token'] + '.json')
        try:
            with secure_open_state(path) as handle:
                pending = json.load(handle)
        except FileNotFoundError:
            return {'confirmed': False, 'reason': 'not_pending'}
        if pending.get('token') != data['token'] or pending.get('phase') is not None:
            return {'confirmed': False, 'reason': 'not_pending'}
        interface = pending.get('interface', '')
        previous = pending.get('previous_connection', '')
        if not IFACE.fullmatch(interface):
            raise ValueError('Invalid pending interface')
        active = run(['nmcli', '-g', 'GENERAL.CONNECTION', 'device', 'show', interface])
        if active.returncode != 0 or not active.stdout.strip() or active.stdout.strip() in (previous, '--'):
            return {'confirmed': False, 'reason': 'new_connection_not_verified'}
        return confirm_recovery(data['token'])
    if action.startswith('hotspot_'):
        name = 'Universal-LED-Setup'
        default = 'ULS-Setup'

        def read_password():
            result = run(['nmcli', '--escape', 'no', '--show-secrets', '-g',
                          '802-11-wireless-security.psk', 'connection', 'show', 'id', name])
            value = result.stdout.removesuffix('\n')
            if result.returncode or not value or '\n' in value:
                raise ValueError('Recovery password unavailable')
            return value

        if action != 'hotspot_password':
            if set(data) != {'action'}:
                raise ValueError('Unexpected hotspot fields')
            if action == 'hotspot_reset':
                data = {'action': 'hotspot_password', 'password': default}
            else:
                mode = run(['nmcli', '-g', '802-11-wireless.mode', 'connection', 'show', 'id', name])
                if mode.returncode or mode.stdout.splitlines() != ['ap']:
                    raise ValueError('Recovery hotspot unavailable')
                value = read_password()
                response = {'ok': True, 'default': value == default}
                if action == 'hotspot_view':
                    response['password'] = value
                return response
        if set(data) != {'action', 'password'}:
            raise ValueError('Invalid hotspot password request')
        password = data['password']
        if not isinstance(password, str) or not 8 <= len(password.encode('utf-8')) <= 63 or not password.isascii() or not password.isprintable():
            raise ValueError('Hotspot password must contain 8-63 printable ASCII characters')
        # Restrict the operation to the dedicated AP profile. Never pass the
        # password in argv or include nmcli stdout/stderr in the response.
        profile = run(['nmcli', '-g', '802-11-wireless.mode', 'connection', 'show', 'Universal-LED-Setup'])
        if profile.returncode != 0 or profile.stdout.strip() != 'ap':
            raise ValueError('Universal-LED-Setup hotspot profile is missing')
        # The saved PSK is the physical setup display's source of truth.
        # Do not change it while clients are using the currently applied PSK.
        active = run(['nmcli', '-g', 'NAME', 'connection', 'show', '--active'])
        if active.returncode != 0 or 'Universal-LED-Setup' in active.stdout.splitlines():
            raise ValueError('Change the hotspot password after leaving setup mode')
        # Interactive editor receives commands over stdin, keeping the secret
        # out of process arguments. Quote through the nmcli editor parser.
        if password != password.strip() or any(c in password for c in ('\\', '"', "'")):
            raise ValueError('Avoid quotes, backslashes and leading or trailing whitespace')
        script = 'set wifi-sec.psk ' + password + '\nsave persistent\nquit\n'
        result = run(['nmcli', 'connection', 'edit', name], input=script)
        if result.returncode or read_password() != password:
            return {'ok': False, 'error': 'Hotspot password verification failed'}
        try:
            store_recovery_password(password)
        except OSError:
            return {'ok': False, 'error': 'Password changed but private backup failed. Run hotspot provisioning locally.'}
        return {'ok': True, 'default': password == default,
                'message': 'Hotspot password saved for next activation'}
    if action == 'hotspot':
        if set(data) != {'action', 'enabled'} or type(data['enabled']) is not bool:
            raise ValueError('Invalid hotspot request')
        # Only toggle a pre-provisioned, fixed-name connection.
        result = run(['nmcli', 'connection', 'up' if data['enabled'] else 'down',
                      'id', 'Universal-LED-Setup'])
        return {'ok': result.returncode == 0}
    if action == 'connect_saved':
        allowed = {'action', 'interface', 'previous_connection', 'target_ssid', 'profile_uuid'}
    else:
        allowed = {'action', 'interface', 'previous_connection', 'target_ssid', 'password'}
    if set(data) != allowed:
        raise ValueError('Unexpected connection fields')
    from universal_led.wifi_recovery_scheduler import arm_recovery, validate_target
    interface = data['interface']
    previous = data['previous_connection']
    ssid = data['target_ssid']
    validate_target(interface, previous)
    if not isinstance(ssid, str) or not 1 <= len(ssid.encode('utf-8')) <= 32 or any(ord(c) < 32 for c in ssid):
        raise ValueError('Invalid SSID')
    if action == 'connect_saved':
        profile = data['profile_uuid']
        if not isinstance(profile, str) or not UUID.fullmatch(profile):
            raise ValueError('Invalid UUID')
        args = ['nmcli', '--wait', '45', 'connection', 'up', 'uuid', profile, 'ifname', interface]
        stdin = None
    else:
        password = data['password']
        if not isinstance(password, str) or (password and not 8 <= len(password) <= 63):
            raise ValueError('Invalid Wi-Fi password')
        # nmcli --ask consumes a secret through stdin rather than argv.
        # The web server passes it only over the local sudo helper stdin.
        args = ['nmcli', '--ask', '--wait', '45', 'device', 'wifi', 'connect', ssid, 'ifname', interface]
        stdin = password + '\n' if password else None
    # Never trust a browser-supplied rollback target. Confirm the actual active
    # Wi-Fi connection on this interface before scheduling any change.
    active = run(['nmcli', '-g', 'GENERAL.CONNECTION', 'device', 'show', interface])
    if active.returncode != 0 or active.stdout.strip() != previous:
        raise ValueError('Previous Wi-Fi connection does not match current state')
    token = arm_recovery(interface, previous)
    try:
        result = run(args, input=stdin)
        ok = result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    # A phone connected to the recovery AP loses its HTTP route as soon as
    # the board joins the new network. Only in that case, verify the actual
    # local client connection and cancel rollback without browser confirmation.
    if ok and previous == 'Universal-LED-Setup':
        try:
            active = run(['nmcli', '--escape', 'no', '-g', 'GENERAL.CONNECTION,IP4.ADDRESS',
                          'device', 'show', interface])
            values = active.stdout.splitlines()
            if active.returncode == 0 and len(values) >= 2 and values[0] not in ('', '--', previous):
                details = run(['nmcli', '--escape', 'no', '-g',
                               '802-11-wireless.mode,802-11-wireless.ssid',
                               'connection', 'show', 'id', values[0]])
                if (details.returncode == 0
                        and details.stdout.splitlines() == ['infrastructure', ssid]
                        and not ipaddress.IPv4Interface(values[1]).ip.is_link_local
                        and not ipaddress.IPv4Interface(values[1]).ip.is_unspecified):
                    from universal_led.wifi_recovery_confirmation import confirm_recovery
                    confirmed = confirm_recovery(token)
                    if confirmed.get('confirmed'):
                        return {'ok': True, 'confirmed': True, 'token': token,
                                'confirmation_required': False,
                                'message': 'Connection verified on the local network'}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass  # The independently armed rollback remains authoritative.
    return {'ok': ok, 'token': token, 'confirmation_required': True,
            'message': 'Connection requested' if ok else 'Connection failed; rollback remains armed'}


def main():
    try:
        if os.geteuid() != 0:
            raise PermissionError('Root required')
        raw = sys.stdin.buffer.read(4097)
        if len(raw) > 4096:
            raise ValueError('Request too large')
        data = json.loads(raw)
        from universal_led.wifi_control_lock import control_lock
        try:
            with control_lock():
                print(json.dumps(execute(data)))
        except BlockingIOError:
            raise ValueError('Wi-Fi recovery is in progress; retry shortly')
    except (ValueError, PermissionError, OSError, RuntimeError) as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}))
        sys.exit(1)


if __name__ == '__main__':
    main()
