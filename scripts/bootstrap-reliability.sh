#!/usr/bin/env bash
# Run as the checkout owner with a reviewed full commit ID.
set -euo pipefail
cd /opt/uls/app
branch=feature/0.12.0-reliability
target=${1:?Supply the reviewed full commit ID}
[[ $target =~ ^[0-9a-f]{40}$ && $(git branch --show-current) == "$branch" ]] ||
  { echo "Check target SHA and installed branch." >&2; exit 1; }
status=$(git status --porcelain)
[[ -z "$status" ]] || { echo "Local changes. Stopping." >&2; exit 1; }
git merge-base --is-ancestor HEAD "$target"
tmp=$(sudo mktemp -d /run/uls-bootstrap.XXXXXXXX)
trap 'sudo rm -f "$tmp/update"; sudo rmdir "$tmp"' EXIT
git show "$target:scripts/uls-update" | sudo tee "$tmp/update" >/dev/null
echo "f9df04eafc90c9a991e87f55ea4dba4be91d3b72a30dd733db74525de2e435de  $tmp/update" | sudo sha256sum -c -
sudo bash "$tmp/update" --repair-readability
sudo -u uls /opt/uls/venv/bin/python -B -c 'import universal_led.configurator'
sudo systemctl restart uls-web.service
ready() {
  systemctl is-active --quiet uls-web.service &&
    [[ $(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' --max-time 2 http://127.0.0.1:8080/health) == 200 ]]
}
for i in {1..30}; do
  if ready && sleep 1 && ready; then break; fi
  if (( i == 30 )); then
    echo "Original service unhealthy. Inspect sudo journalctl -u uls-web.service -n 40" >&2
    exit 1
  fi
  sleep 1
done
echo "Original web service ready. Starting pinned update."
sudo env ULS_EXPECTED_COMMIT="$target" bash "$tmp/update"
[[ $(git rev-parse HEAD) == "$target" ]]
git status --short --branch
sudo ulsctl health
