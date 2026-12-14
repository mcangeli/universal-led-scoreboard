"""Standalone website companion API. Deploy behind HTTPS, separate from ULS web.

No request IP, user agent, raw install ID or individual installation endpoint is
stored/exposed by this application. Reverse proxy logs need their own policy.
"""
from __future__ import annotations
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import stat
import time

from .install_reporting import HEARTBEAT_PATH, SCHEMA, VERSION_RE, valid_install_id
from .public_demo import DEMO_CSS, DEMO_HTML, DEMO_JS, demo_payload

STATS_PATH = '/api/v1/installations/stats'
DAY = 86400
RETENTION = 8 * DAY
MAX_BODY = 512
MAX_INSTALLATIONS = 100_000


class ReportingStore:
    def __init__(self, database, *, clock=time.time):
        self.database = Path(database)
        self.clock = clock
        self.database.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(self.database, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                raise OSError('Invalid reporting database')
            os.fchmod(fd, 0o600)
        finally:
            os.close(fd)
        with closing(self.connect()) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS installations ('
                       'identity_hash TEXT PRIMARY KEY, version TEXT NOT NULL, last_seen INTEGER NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS installations_seen ON installations(last_seen)')
            db.commit()

    def connect(self):
        return sqlite3.connect(self.database, timeout=3)

    def _prune(self, db, now):
        db.execute('DELETE FROM installations WHERE last_seen < ?', (now-RETENTION,))

    def purge(self):
        with closing(self.connect()) as db, db:
            self._prune(db, int(self.clock()))

    def record(self, payload):
        if (not isinstance(payload,dict) or set(payload) != {'schema','installation_id','version'}
                or type(payload['schema']) is not int or payload['schema'] != SCHEMA
                or not valid_install_id(payload['installation_id'])
                or not isinstance(payload['version'],str) or not VERSION_RE.fullmatch(payload['version'])):
            raise ValueError('Invalid heartbeat')
        now = int(self.clock())
        key = hashlib.sha256(payload['installation_id'].encode('ascii')).hexdigest()
        with closing(self.connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            self._prune(db, now)
            existing = db.execute('SELECT last_seen FROM installations WHERE identity_hash=?',(key,)).fetchone()
            if not existing and db.execute('SELECT COUNT(*) FROM installations').fetchone()[0] >= MAX_INSTALLATIONS:
                return False
            # Duplicate requests cannot inflate the count; frequent identical
            # updates are coalesced. Timestamp is assigned by this server.
            if existing is None or existing[0] <= now-60 or existing[0] > now:
                db.execute('INSERT INTO installations(identity_hash,version,last_seen) VALUES(?,?,?) '
                           'ON CONFLICT(identity_hash) DO UPDATE SET version=excluded.version,last_seen=excluded.last_seen',
                           (key,payload['version'],now))
        return True

    def stats(self):
        now = int(self.clock())
        with closing(self.connect()) as db, db:
            self._prune(db,now)
            active, weekly = db.execute(
                'SELECT COUNT(CASE WHEN last_seen >= ? THEN 1 END), COUNT(*) '
                'FROM installations WHERE last_seen BETWEEN ? AND ?',
                (now-DAY,now-7*DAY,now)).fetchone()
        return {'schema':SCHEMA,'active_24h':active,'active_7d':weekly,
                'as_of':datetime.fromtimestamp(now,timezone.utc).isoformat()}


def create_app(database=None, *, clock=time.time):
    database = database or os.environ.get('ULS_REPORTING_DB')
    if not database:
        raise ValueError('Set ULS_REPORTING_DB to a private SQLite database path')
    store = ReportingStore(database,clock=clock)

    def app(environ, start_response):
        path, method = environ.get('PATH_INFO',''), environ.get('REQUEST_METHOD','')

        def response(status, value=None, *, mime='application/json; charset=utf-8', cache='no-store', extra=()):
            if value is None:
                data = b''
            elif isinstance(value,str):
                data = value.encode('utf-8')
            else:
                data = json.dumps(value,separators=(',',':')).encode('utf-8')
            headers = [('Content-Type',mime),('Content-Length',str(len(data))),
                       ('Cache-Control',cache),('X-Content-Type-Options','nosniff'),
                       ('Referrer-Policy','no-referrer'),*extra]
            start_response(status,headers)
            return [data]

        try:
            if path == HEARTBEAT_PATH:
                if method != 'POST':
                    return response('405 Method Not Allowed',{'error':'POST required'},extra=(('Allow','POST'),))
                if environ.get('CONTENT_TYPE','').split(';')[0].strip().lower() != 'application/json':
                    return response('415 Unsupported Media Type',{'error':'JSON required'})
                try:
                    length = int(environ.get('CONTENT_LENGTH',''))
                except ValueError:
                    return response('411 Length Required',{'error':'Length required'})
                if not 0 < length <= MAX_BODY:
                    return response('413 Payload Too Large',{'error':'Invalid body size'})
                try:
                    raw = environ['wsgi.input'].read(length)
                    if len(raw) != length:
                        raise ValueError('Incomplete body')
                    payload = json.loads(raw)
                    accepted = store.record(payload)
                except (ValueError, UnicodeError, RecursionError):
                    return response('400 Bad Request',{'error':'Invalid heartbeat'})
                if not accepted:
                    return response('503 Service Unavailable',{'error':'Reporting temporarily unavailable'})
                return response('204 No Content')

            routes = {STATS_PATH,'/demo','/demo/','/demo/demo.css','/demo/demo.js','/demo/frame.json'}
            if path not in routes:
                return response('404 Not Found',{'error':'Not found'})
            if method != 'GET':
                return response('405 Method Not Allowed',{'error':'GET required'},extra=(('Allow','GET'),))
            if path == STATS_PATH:
                return response('200 OK',store.stats(),cache='public, max-age=60')
            if path in ('/demo','/demo/'):
                return response('200 OK',DEMO_HTML,mime='text/html; charset=utf-8',extra=(
                    ('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"),))
            if path == '/demo/demo.css':
                return response('200 OK',DEMO_CSS,mime='text/css; charset=utf-8',cache='public, max-age=300')
            if path == '/demo/demo.js':
                return response('200 OK',DEMO_JS,mime='text/javascript; charset=utf-8',cache='public, max-age=300')
            return response('200 OK',demo_payload(int(clock())),cache='public, max-age=1')
        except (OSError,sqlite3.Error):
            return response('503 Service Unavailable',{'error':'Temporarily unavailable'})
    return app


def main():
    parser = argparse.ArgumentParser(description='ULS reporting/demo local development server or retention cleanup')
    parser.add_argument('--database',default=os.environ.get('ULS_REPORTING_DB'),required=False)
    parser.add_argument('--port',type=int,default=8766)
    parser.add_argument('--purge',action='store_true',help='Remove expired records and exit')
    args = parser.parse_args()
    if not args.database:
        parser.error('--database or ULS_REPORTING_DB is required')
    if args.purge:
        ReportingStore(args.database).purge()
        return
    from wsgiref.simple_server import WSGIRequestHandler, make_server
    class QuietHandler(WSGIRequestHandler):
        def log_message(self, *args):
            pass
    # Development use only; production requires a proper WSGI host behind HTTPS.
    with make_server('127.0.0.1',args.port,create_app(args.database),handler_class=QuietHandler) as server:
        print(f'ULS reporting/demo on http://127.0.0.1:{args.port} (development)',flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
