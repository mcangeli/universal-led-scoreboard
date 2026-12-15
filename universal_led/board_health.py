"""Read-only, allowlisted local diagnostics; no provider requests or raw logs."""
from __future__ import annotations

import math
import shutil
import stat
import subprocess
import threading
import time
from pathlib import Path

from . import __version__
from .matrix_settings import load_matrix_settings
from .system_diagnostics import service_status
from .wifi_diagnostics import _split_nmcli

SPORTS = ('mlb','nhl','nba','wnba','nfl','cfb','mls','nwsl','english','f1','nascar')
FEED_STATES = ('running','starting','stale','error','disabled','idle','unavailable')
SERVICE_STATES = ('active','inactive','failed','activating','deactivating','reloading','unavailable','not-installed')
PRIORITIES = ('normal','live','scoring_alert','plugin_override','race_alert')


def _choice(value, options):
    return value if isinstance(value, str) and value in options else 'unavailable'


def _number(value, lo=0, hi=10**10):
    return value if type(value) in (int,float) and lo <= value <= hi and math.isfinite(value) else None


def _dict(value):
    return value if isinstance(value, dict) else {}


def _count(values):
    return len(values) if isinstance(values, (tuple,list,dict)) else None


def _snapshot(callback, fallback=None):
    if callback is None:
        return fallback
    try:
        return callback()
    except Exception:
        # Worker errors can contain credentials, URLs or locations.
        return fallback


def _read(path, limit=16384):
    try:
        with open(path, encoding='ascii', errors='replace') as stream:
            return stream.read(limit)
    except OSError:
        return ''


def _local_metrics(directory):
    memory = {}
    for line in _read('/proc/meminfo').splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0] in ('MemTotal:', 'MemAvailable:'):
            try:
                memory[parts[0]] = round(int(parts[1]) / 1024)
            except ValueError:
                pass
    try:
        usage = shutil.disk_usage(directory)
        disk_free, disk_total = (round(v / 1073741824, 2) for v in (usage.free, usage.total))
    except OSError:
        disk_free = disk_total = None
    try:
        temperature = _number(int(_read('/sys/class/thermal/thermal_zone0/temp',128).strip()) / 1000, -40, 150)
    except ValueError:
        temperature = None
    try:
        load = _number(float(_read('/proc/loadavg',128).split()[0]))
    except (IndexError,ValueError):
        load = None
    try:
        uptime = _number(int(float(_read('/proc/uptime',128).split()[0])))
    except (IndexError,ValueError,OverflowError):
        uptime = None
    return {'temperature_c':temperature,'memory_total_mib':_number(memory.get('MemTotal:')),
            'memory_available_mib':_number(memory.get('MemAvailable:')),
            'storage_free_gib':disk_free,'storage_total_gib':disk_total,
            'load_1m':load,'host_uptime_seconds':uptime}


def _command(args):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=2, check=False)
        return result.stdout if result.returncode == 0 else None
    except (OSError,subprocess.TimeoutExpired):
        return None


def _network():
    # Local NetworkManager snapshot only; no connection test, address lookup,
    # scan, or internet probe. Do not include interface/profile/SSID names.
    raw = _command(['nmcli','--terse','--escape','yes','--fields','TYPE,STATE,CONNECTION','device','status'])
    wifi = ethernet = hotspot = None
    if raw is not None:
        wifi = ethernet = hotspot = False
        for line in raw.splitlines():
            parts = _split_nmcli(line)
            if len(parts) < 3 or parts[1] != 'connected':
                continue
            if parts[0] == 'ethernet':
                ethernet = True
            if parts[0] == 'wifi':
                if parts[2] == 'Universal-LED-Setup':
                    hotspot = True
                else:
                    wifi = True
    routes = _read('/proc/net/route').splitlines()
    default = None
    if routes:
        default = False
        for line in routes[1:]:
            parts = line.split()
            try:
                if len(parts) >= 8 and parts[1] == '00000000' and parts[7] == '00000000' and int(parts[3], 16) & 1:
                    default = True
                    break
            except ValueError:
                continue
    return {'wifi_connected':wifi,'ethernet_connected':ethernet,'recovery_profile_active':hotspot,
            'ipv4_default_route':default}


def _matrix(directory):
    raw = _command(['systemctl','show','uls-matrix.service','--property=LoadState,ActiveState','--no-pager'])
    fields = dict(line.split('=',1) for line in (raw or '').splitlines() if '=' in line)
    state = 'not-installed' if fields.get('LoadState') == 'not-found' else _choice(fields.get('ActiveState'),SERVICE_STATES)
    settings = _snapshot(lambda: load_matrix_settings(Path(directory)/'matrix.json'), {})
    return {'state':state,'configured_enabled':settings.get('enabled') if type(settings.get('enabled')) is bool else None}


def _frame(path, now):
    if path is None:
        return {'state':'unavailable','age_seconds':None}
    try:
        metadata = Path(path).stat()
        age = _number(now - metadata.st_mtime)
        if not stat.S_ISREG(metadata.st_mode) or age is None:
            return {'state':'unavailable','age_seconds':None}
        return {'state':'fresh' if age <= 15 else 'stale','age_seconds':round(age,1)}
    except OSError:
        return {'state':'unavailable','age_seconds':None}


def _age(stamp, now):
    stamp = _number(stamp)
    return round(now-stamp) if stamp is not None and stamp <= now else None


def collect(directory, *, frame_path=None, sports_status=None, rotation_status=None,
            plugin_status=None, news_status=None, now=None):
    """Only explicitly named enums, booleans, bounded counts and measurements.

    Do not serialize callbacks, raw errors, config values, arbitrary strings,
    plugin IDs, feed names or addresses. The downloadable report is identical
    to the authenticated health view; nothing is automatically uploaded.
    """
    from .sport_settings import load_settings
    now = time.time() if now is None else now
    settings = _dict(_snapshot(lambda:load_settings(directory), {}))
    selected = _dict(settings.get('sports'))
    providers = _dict(_snapshot(sports_status, {}))
    feeds = []
    for name in SPORTS:
        entry = _dict(providers.get(name))
        enabled = _dict(selected.get(name)).get('enabled')
        feeds.append({'sport':name,'enabled':enabled if type(enabled) is bool else None,
                      'state':_choice(entry.get('state'),FEED_STATES),
                      'error':bool(entry.get('error')) if entry else None,
                      'last_success_age_seconds':_age(entry.get('last_success'), now)})
    rotation = _dict(_snapshot(rotation_status, {}))
    plugin_entries = _snapshot(plugin_status)
    plugins = None
    if isinstance(plugin_entries, (list,tuple)):
        plugins = {key:0 for key in ('healthy','degraded','quarantined','unavailable')}
        for item in plugin_entries:
            state = _choice(_dict(item).get('status'),('healthy','degraded','quarantined'))
            plugins[state] += 1
    news = _dict(_snapshot(news_status, {}))
    counts = _dict(news.get('counts'))
    service = _dict(_snapshot(service_status, {}))
    return {'schema':1,'uls_version':__version__,
            'resources':_local_metrics(directory),'network':_network(),
            'web_service':_choice(service.get('state'),SERVICE_STATES),
            'matrix':_matrix(directory),'published_frame':_frame(frame_path,now),
            'sports':feeds,'plugins':plugins,
            'rotation':{'priority':_choice(rotation.get('priority'),PRIORITIES),
                        'capacity_exceeded':rotation.get('capacity_exceeded') if type(rotation.get('capacity_exceeded')) is bool else None,
                        'eligible_count':_count(rotation.get('eligible_sources')),
                        'overdue_count':_count(rotation.get('overdue')),
                        'error_count':_count(rotation.get('provider_errors')),
                        'minimum_cycle_seconds':_number(rotation.get('minimum_cycle_seconds')),
                        'maximum_wait_seconds':_number(rotation.get('maximum_wait_seconds'))},
            'news':{'running':news.get('running') if type(news.get('running')) is bool else None,
                    'cached_headlines':sum(_number(v,hi=100000) or 0 for v in counts.values()) if news else None,
                    'source_errors':_count(news.get('custom_errors')),
                    'error':bool(news.get('error')) if news else None}}


class HealthSnapshot:
    """Share one bounded local probe across repeated authenticated reads."""
    def __init__(self, directory, **callbacks):
        self.directory = directory
        self.callbacks = callbacks
        self.snapshot = None
        self.expires = 0
        self.lock = threading.Lock()

    def get(self):
        with self.lock:
            if self.snapshot is None or time.monotonic() >= self.expires:
                self.snapshot = collect(self.directory, **self.callbacks)
                self.expires = time.monotonic() + 10
            return self.snapshot
