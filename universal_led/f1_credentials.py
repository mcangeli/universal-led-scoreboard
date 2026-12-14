"""Private, write-only OpenF1 account storage; not part of portable settings."""
import json
import os
from pathlib import Path
import stat
import tempfile

MAX_CREDENTIAL_BYTES = 8192


def _path(directory):
    # The installer reserves secrets/ for the root-only recovery hotspot.
    # Dashboard account data belongs to the unprivileged web service instead.
    # Do not fall back to the old candidate's file after an account is removed.
    return Path(directory) / 'account-private' / 'openf1.json'


def _validate(username, password):
    if (not isinstance(username, str) or not isinstance(password, str)
            or not username.strip() or not password.strip()
            or len(username) > 256 or len(password) > 1024
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in username + password)):
        raise ValueError('Enter a valid OpenF1 username and password')
    return username.strip(), password


def _account(directory):
    """Return source and pair internally; unsafe files never supply credentials."""
    path = _path(directory)
    try:
        if path.parent.is_symlink():
            raise OSError('Unsafe account directory')
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        pair = (os.getenv('ULS_OPENF1_USERNAME', ''), os.getenv('ULS_OPENF1_PASSWORD', ''))
        return ('environment', pair) if all(pair) else ('none', ('', ''))
    except OSError:
        return 'unreadable', ('', '')
    try:
        with os.fdopen(fd, 'rb') as stream:
            metadata = os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
                return 'unreadable', ('', '')
            raw = stream.read(MAX_CREDENTIAL_BYTES + 1)
        if len(raw) > MAX_CREDENTIAL_BYTES:
            return 'unreadable', ('', '')
        value = json.loads(raw)
        if not isinstance(value, dict) or set(value) != {'username', 'password'}:
            return 'unreadable', ('', '')
        return 'dashboard', _validate(value['username'], value['password'])
    except (OSError, ValueError, UnicodeError):
        return 'unreadable', ('', '')


def load_openf1_credentials(directory):
    return _account(directory)[1]


def account_status(directory):
    source, pair = _account(directory)
    # Neither identifier nor password is returned to the browser.
    return {'source': source, 'configured': all(pair),
            'has_saved': source in ('dashboard', 'unreadable')}


def save_openf1_credentials(directory, username, password):
    username, password = _validate(username, password)
    path = _path(directory)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink():
        raise OSError('Unsafe account directory')
    fd, name = tempfile.mkstemp(prefix='.openf1-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump({'username': username, 'password': password}, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)
    return account_status(directory)


def clear_openf1_credentials(directory):
    path = _path(directory)
    if path.parent.is_symlink():
        raise OSError('Unsafe account directory')
    path.unlink(missing_ok=True)
    # A pre-existing service environment account remains a valid fallback.
    return account_status(directory)
