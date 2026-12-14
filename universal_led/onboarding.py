"""Local state for a guided setup tour; never writes operational settings."""
from __future__ import annotations

import argparse
import json
import os
import stat
import tempfile
import threading
from pathlib import Path

STEP_COUNT = 6
_FILENAME = 'setup-guide.json'
_LOCK = threading.RLock()


def status(directory):
    path = Path(directory) / _FILENAME
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            metadata = os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
                raise ValueError('Unsafe setup state')
            raw = stream.read(1025)
        if len(raw) > 1024:
            raise ValueError('Oversized setup state')
        data = json.loads(raw)
        if (not isinstance(data, dict) or set(data) != {'state', 'step'} or
                data['state'] not in ('pending', 'deferred', 'completed') or
                type(data['step']) is not int or not 0 <= data['step'] < STEP_COUNT or
                (data['state'] == 'completed' and data['step'] != STEP_COUNT - 1)):
            raise ValueError('Invalid setup state')
        return data
    except FileNotFoundError:
        # Existing boards have no marker: never interrupt normal operation.
        return {'state': 'available', 'step': 0}
    except (OSError, ValueError, TypeError):
        return {'state': 'unavailable', 'step': 0}


def _save(directory, data):
    path = Path(directory) / _FILENAME
    fd, temporary = tempfile.mkstemp(prefix='.setup-guide-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            os.fchmod(stream.fileno(), 0o600)
            json.dump(data, stream, separators=(',', ':'))
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)
    return data


def initialize(directory):
    """Fresh installer only; idempotent when resumed or invoked twice."""
    with _LOCK:
        current = status(directory)
        if current['state'] == 'available':
            return _save(directory, {'state': 'pending', 'step': 0})
        return current


def advance(directory, action):
    if not isinstance(action, str) or action not in ('start','next','back','defer','complete'):
        raise ValueError('Invalid setup action')
    with _LOCK:
        data = status(directory)
        state, step = data['state'], data['step']
        if state == 'unavailable':
            raise ValueError('Setup progress is unavailable; check local storage')
        if action == 'start':
            data = {'state': 'pending', 'step': step if state in ('pending','deferred') else 0}
        elif state != 'pending':
            raise ValueError('Start or resume the setup guide first')
        elif action == 'next':
            data = {'state': 'pending', 'step': min(STEP_COUNT - 1, step + 1)}
        elif action == 'back':
            data = {'state': 'pending', 'step': max(0, step - 1)}
        elif action == 'defer':
            data = {'state': 'deferred', 'step': step}
        elif step == STEP_COUNT - 1:
            data = {'state': 'completed', 'step': step}
        else:
            raise ValueError('Continue to the final step before finishing')
        return _save(directory, data)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='Initialize setup guide on a fresh installation')
    parser.add_argument('--initialize', required=True, metavar='CONFIG_DIR')
    args = parser.parse_args()
    initialize(args.initialize)
