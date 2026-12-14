# Optional installation reporting and public demo

ULS 0.10.0 introduces two independent capabilities for a project website: aggregate
installation activity, and a public LED demo. Neither requires making a home board
or its configurator reachable from the Internet. The intended project host is
`uls.dadstoolbx.com`; it is not assumed to exist or be ready.

## What an installation shares

Reporting is **off by default**, including upgraded boards. No recipient is
configured by default. An administrator sees the exact configured HTTPS endpoint
in **System → Optional installation reporting** and must explicitly enable and
save their preference. Each report contains just:

- Reporting schema version (1).
- A randomly generated UUIDv4, unrelated to any device or user identifier.
- The installed ULS package version.

The receiver necessarily sees the connection's source IP at the network layer,
but the supplied receiver does not persist that address, hostname, Wi-Fi
credentials, location, sports preferences, frames or user details. The application
stores a SHA-256 hash of the random ID, the package version and the server's last
seen time in a private SQLite database. Configure the front-end web server,
hosting provider and any monitoring systems not to retain identifiable request
logs or payloads. Publish a clear privacy statement before opening the endpoint.

A background worker sends a heartbeat after opt-in and then approximately every
six hours (with up to 15 minutes of jitter), retrying failures after one hour.
Only HTTPS to the exact consented endpoint is accepted; redirects are refused.
Rendering does not wait for reporting. The receiver cannot send commands or
install updates.

The consent and ID are local to the board, stored in an owner-only file under the
configuration directory's `secrets/` directory, outside portable backups. Opt-out
deletes the local ID and stops future requests. A request already in progress
may finish. Changing the receiver requires fresh consent and a new ID. Avoid
cloning identity files onto other boards.

The website shows **active reporting installations**, not the exact number of
boards ever installed. Unique IDs seen in the last 24 hours and seven days are
counted independently; repeated reports from one ID do not inflate totals.
Records expire after eight days. This intentionally avoids a permanent install
registry. Reinstalls, cloned images, offline boards, nonparticipating boards or
fabricated reports can make the estimate differ from physical deployments.
The public API does not reveal individual IDs, IP addresses or versions.

## Website companion service

On a separate website host, check out a tested ULS revision, install its usual
Python dependencies (no GPIO hardware or dashboard credentials required), and
try the loopback-only development server:

```sh
python -m universal_led.reporting_server --database ./private/reporting.sqlite3 --port 8766
```

Visit `http://127.0.0.1:8766/demo` locally, and fetch
`http://127.0.0.1:8766/api/v1/installations/stats` to see the empty counter.
The development server is not intended for direct Internet exposure.

For production, use a dedicated unprivileged service user, private database
directory outside the web root, a production WSGI server and a TLS reverse proxy.
For example, with Gunicorn installed in the website's virtual environment:

```sh
ULS_REPORTING_DB=/var/lib/uls-public/reporting.sqlite3 \
gunicorn --bind 127.0.0.1:8766 --workers 2 --threads 2 \
  'universal_led.reporting_server:create_app()'
```

Provision and restrict access to that database directory first. Configure the
reverse proxy to forward only these paths to the WSGI process, leaving the
landing page and other website routes under the web host's control:

| Route | Method | Purpose |
| --- | --- | --- |
| `/api/v1/installations/heartbeat` | POST | Receive a schema-1 heartbeat; 204 on acceptance |
| `/api/v1/installations/stats` | GET | Aggregate 24h/7d counts |
| `/demo` and `/demo/` | GET | Read-only interactive LED demo |
| `/demo/frame.json` | GET | Synthetic framebuffer |
| `/demo/demo.js`, `/demo/demo.css` | GET | Demo assets |

Require HTTPS, implement proxy request-rate and body-size limits (heartbeat
bodies are at most 512 bytes), request/read timeouts and general abuse protection,
and do not publish the backend port. Do not proxy the ULS configurator, private
framebuffer, Wi-Fi or system APIs. The receiver is deliberately unauthenticated
to avoid an enrollment service; deduplication and a bounded database are not
proof that a sender owns a physical board. Treat arbitrary sender IDs as
untrusted. Configure aggregate caching, and do not log IDs, IPs or raw requests.

Automatic expiry is applied when reporting/stats calls arrive. Also schedule a
daily cleanup, including when the site receives no traffic, with the same
database path, working directory, Python environment and service user:

```sh
python -m universal_led.reporting_server --database /var/lib/uls-public/reporting.sqlite3 --purge
```

Apply the same retention policy to snapshots/backups. Do not make the SQLite
database or its journals available through the website.

JSON from the stats endpoint has `schema`, `active_24h`, `active_7d` and
`as_of` (UTC). It is same-origin and cached for up to a minute. Display counts as
"Active reporting installations" with the time window and last update.
For instance, a website can fetch `/api/v1/installations/stats` and insert
the numeric result using `textContent`, and link directly to `/demo`.

The demo uses real ULS 64×32 rendering with synthetic baseball, Formula 1 and
NASCAR scenarios, timing pages and moving circuit maps. It changes continuously,
includes a pause control, and has LED and sharp-pixel previews. It makes no
external provider requests and reads no board configuration or private
framebuffer. Clearly label it as a simulated demo rather than a live sports
feed. A same-origin iframe is also supported.

## Connect a test board after the HTTPS receiver is ready

On the standard systemd installation, set the approved receiver in a service
drop-in rather than in portable board settings:

```sh
sudo systemctl edit uls-web.service
```

Add:

```ini
[Service]
Environment=ULS_REPORTING_URL=https://uls.dadstoolbx.com/api/v1/installations/heartbeat
```

Then restart the service and open **System → Optional installation reporting**:

```sh
sudo systemctl restart uls-web.service
```

Verify the displayed recipient, opt in and save. Within a few seconds the first
heartbeat should be attempted. A successful report shows the last acknowledged
time in the dashboard; inspect the aggregate stats endpoint (allow for its
cache). Opt out, verify reporting stops, and verify that previous activity ages
out of each window. A normal update preserves the local preference but does not
enable reporting automatically.

Do not connect boards until the receiver, TLS, privacy policy, retention,
rate limiting and operational deployment have been validated. No production
receiver is activated by installing the ULS version alone.
