"""Consent-bound one-way installation heartbeat. Disabled by default.

No telemetry is sent from a renderer, from a browser, or before explicit
administrator consent to the configured HTTPS receiver.
"""
from __future__ import annotations
import json
import os
import re
import stat
import tempfile
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import __version__

SCHEMA = 1
HEARTBEAT_PATH = '/api/v1/installations/heartbeat'
DEFAULT_ENDPOINT = 'https://uls.dadstoolbx.com' + HEARTBEAT_PATH
INTERVAL = 6 * 3600
RETRY = 3600
MAX_STATE_BYTES = 4096
VERSION_RE = re.compile(r'[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}(?:-[A-Za-z0-9.-]{1,24})?\Z')


def valid_install_id(value):
    try:
        ident = uuid.UUID(value)
        return ident.version == 4 and ident.variant == uuid.RFC_4122 and str(ident) == value
    except (ValueError, TypeError, AttributeError):
        return False


def validate_endpoint(value):
    if not isinstance(value, str) or not value or len(value) > 512 or any(c.isspace() for c in value):
        return None
    try:
        url = urlsplit(value)
        port = url.port  # validates malformed ports
        if (url.scheme != 'https' or not url.hostname or url.username is not None or
                url.password is not None or url.query or url.fragment or url.path != HEARTBEAT_PATH):
            return None
        if port is not None and not 1 <= port <= 65535:
            return None
        return value
    except ValueError:
        return None


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # a recipient must never redirect a consented heartbeat


def send_heartbeat(endpoint, payload):
    if validate_endpoint(endpoint) is None:
        raise ValueError('Invalid reporting endpoint')
    # A new HTTPS request with a fixed UA; no cookies or device-specific headers.
    body = json.dumps(payload, separators=(',', ':')).encode('ascii')
    request = Request(endpoint, data=body, method='POST', headers={
        'Content-Type': 'application/json',
        'User-Agent': 'Universal-LED-Scoreboard-Reporting/1',
    })
    with build_opener(_NoRedirect()).open(request, timeout=8) as response:
        if response.status != 204:
            raise OSError('Heartbeat not acknowledged')
        # No commands or remote configuration are accepted in a response.


class InstallReporter:
    def __init__(self, config_dir, *, endpoint=None, sender=send_heartbeat, clock=time.time,
                 version=__version__):
        # The recovery hotspot provisioner owns config_dir/secrets as root.
        # Keep consent in the web service's own private, nonportable storage
        # rather than relaxing that root-only directory. An older candidate's
        # consent is not imported; administrators must explicitly opt in again.
        self.path = Path(config_dir) / 'reporting-private' / 'install-reporting.json'
        # A configured recipient alone does not grant consent. An explicitly
        # empty or invalid environment override disables reporting instead of
        # silently falling back to the official recipient.
        self.endpoint = validate_endpoint(os.getenv('ULS_REPORTING_URL', DEFAULT_ENDPOINT)
                                          if endpoint is None else endpoint)
        if not isinstance(version, str) or not VERSION_RE.fullmatch(version):
            raise ValueError('Invalid reporting version')
        self.version, self.sender, self.clock = version, sender, clock
        self.lock = threading.RLock()
        self.next_retry = 0
        self.error = None
        self.in_flight = False

    def _load(self):
        try:
            if self.path.parent.is_symlink():
                return None
            fd = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, 'rb') as stream:
                metadata = os.fstat(stream.fileno())
                if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077:
                    return None
                raw = stream.read(MAX_STATE_BYTES + 1)
            if len(raw) > MAX_STATE_BYTES:
                return None
            data = json.loads(raw)
            if (not isinstance(data, dict) or set(data) != {'schema','endpoint','installation_id','last_success'}
                    or type(data['schema']) is not int or data['schema'] != SCHEMA
                    or validate_endpoint(data['endpoint']) is None or not valid_install_id(data['installation_id'])):
                return None
            stamp = data['last_success']
            if stamp is not None and (type(stamp) is not int or stamp < 0 or stamp > 2**53):
                return None
            return data
        except (OSError, ValueError, UnicodeError, RecursionError):
            return None  # invalid or unreadable state never grants consent

    def _save(self, data):
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.path.parent.is_symlink():
            raise OSError('Unsafe reporting directory')
        fd, temporary = tempfile.mkstemp(prefix='.install-reporting-', dir=self.path.parent)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as stream:
                os.fchmod(stream.fileno(), 0o600)
                json.dump(data, stream, separators=(',', ':'))
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
        finally:
            Path(temporary).unlink(missing_ok=True)

    def _enabled(self, data):
        return bool(self.endpoint and data and data['endpoint'] == self.endpoint)

    def _scheduled(self, data, now):
        stamp = data['last_success']
        # On an invalid future clock stamp, allow one report rather than waiting indefinitely.
        due = stamp + INTERVAL + (uuid.UUID(data['installation_id']).int % 901) if stamp is not None and stamp <= now else 0
        return max(due, self.next_retry)

    def status(self):
        with self.lock:
            data = self._load()
            enabled = self._enabled(data)
            now = self.clock()
            return {'configured': self.endpoint is not None, 'endpoint': self.endpoint,
                    'enabled': enabled, 'consent_saved': data is not None,
                    'last_success': data['last_success'] if enabled else None,
                    'next_attempt': int(max(now, self._scheduled(data, now))) if enabled else None,
                    'in_flight': bool(enabled and self.in_flight),
                    'error': self.error if enabled else None}

    def set_enabled(self, enabled):
        if type(enabled) is not bool:
            raise ValueError('Explicit reporting preference required')
        with self.lock:
            previous = self._load()
            if enabled:
                if not self.endpoint:
                    raise ValueError('No HTTPS reporting endpoint has been configured')
                if not self._enabled(previous):
                    self._save({'schema':SCHEMA,'endpoint':self.endpoint,
                                'installation_id':str(uuid.uuid4()),'last_success':None})
                    self.next_retry = 0
                    self.error = None
            else:
                # Opting out erases the local ID, without sending a final request.
                if self.path.parent.is_symlink():
                    raise OSError('Unsafe reporting directory')
                self.path.unlink(missing_ok=True)
                self.next_retry = 0
                self.error = None
            return self.status()

    def refresh_once(self):
        with self.lock:
            data = self._load()
            now = self.clock()
            if self.in_flight or not self._enabled(data) or now < self._scheduled(data, now):
                return False
            self.in_flight = True
            payload = {'schema':SCHEMA, 'installation_id':data['installation_id'], 'version':self.version}
        error = None
        try:
            self.sender(self.endpoint, payload)
        except Exception as exc:
            error = 'Heartbeat failed (' + type(exc).__name__ + ')'
        with self.lock:
            self.in_flight = False
            current = self._load()
            # Consent may have been revoked (or a new ID assigned) during the request.
            if not self._enabled(current) or current['installation_id'] != data['installation_id']:
                return False
            if error is None:
                current['last_success'] = max(0, int(self.clock()))
                try:
                    self._save(current)
                    self.next_retry = 0
                except OSError:
                    error = 'Could not save heartbeat status'
            self.error = error
            if error:
                self.next_retry = self.clock() + RETRY
            return error is None

    def run(self, stop):
        while not stop.is_set():
            self.refresh_once()
            stop.wait(5)
