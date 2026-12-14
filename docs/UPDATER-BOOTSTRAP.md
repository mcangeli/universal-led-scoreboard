# One-time development Pi bootstrap

Use a local console or trusted wired connection, a current backup and stable power. Leave the dashboard updater idle. Both ulsctl and the worker execute the old checkout script directly. Replacing /usr/local/bin/uls-update alone cannot fix them. Do not pull into the live checkout or change permissions recursively.

As the checkout owner, set TARGET to the full reviewed reliability commit supplied with the validation report. The script below stages only the verified updater outside the checkout. The normal lock, candidate tests and recovery remain active.

```bash
(
set -euo pipefail
cd /opt/uls/app
branch=feature/0.12.0-reliability
[[ ${TARGET:?Set TARGET first} =~ ^[0-9a-f]{40}$ ]]
[[ $(git branch --show-current) == "$branch" ]]
status=$(git status --porcelain)
[[ -z "$status" ]]
old=$(git rev-parse HEAD)
[[ $old == 2755ab4* || $old == cb60abe* ]]
systemctl is-active --quiet uls-web.service
curl -fsS http://127.0.0.1:8080/health
git fetch origin "$branch"
[[ $(git rev-parse FETCH_HEAD) == "$TARGET" ]]
git merge-base --is-ancestor "$old" "$TARGET"
tmp=$(sudo mktemp -d /run/uls-bootstrap.XXXXXXXX)
trap 'sudo rm -f "$tmp/update"; sudo rmdir "$tmp"' EXIT
git show "$TARGET:scripts/uls-update" | sudo tee "$tmp/update" >/dev/null
echo "1da9c81c858a0b4ec98a50358b252dc2af58b3bcc7b0afbf7c4114ab1083c5f9  $tmp/update" | sudo sha256sum -c -
sudo env ULS_EXPECTED_COMMIT="$TARGET" bash "$tmp/update"
[[ $(git rev-parse HEAD) == "$TARGET" ]]
git status --short
sudo -u uls /opt/uls/venv/bin/python -c 'import universal_led.configurator'
sudo ulsctl health
)
```

Stop on any error. Check branch, HEAD, clean status, web health and journal against the starting state. A successful rollback still exits nonzero and restores the defective updater. Use this bootstrap again only after diagnosing the failure. An incomplete rollback requires local recovery from the backup. Never retry via the dashboard on the old revision.
