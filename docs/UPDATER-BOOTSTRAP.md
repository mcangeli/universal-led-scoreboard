# Recover an affected development Pi

Use a trusted console or wired connection, stable power and a current backup. Wait for any dashboard job to finish. On 2755ab4 both the dashboard and ulsctl run the old checkout script. Even a successful Git rollback can leave unreadable files. Do not pull into the live checkout, use recursive chmod or repeat the dashboard update.

As the checkout owner set TARGET to the full reviewed reliability SHA from the validation report. Run the following in Bash.

```bash
(
set -euo pipefail
cd /opt/uls/app
[[ ${TARGET:?Set TARGET first} =~ ^[0-9a-f]{40}$ ]]
git fetch origin feature/0.12.0-reliability
[[ $(git rev-parse FETCH_HEAD) == "$TARGET" ]]
git show "$TARGET:scripts/bootstrap-reliability.sh" | bash -s -- "$TARGET"
)
```

The bootstrap verifies the staged updater digest in a root-only temporary directory. Under the normal updater lock it restores read access to tracked runtime files and traversal of their directories, checks access as uls, then restarts the original web service and requires two HTTP 200 responses before upgrading. It leaves private data and Git metadata alone. The corrected updater independently pins the remote tip, tests the candidate and checks readability on deployment and rollback.

Stop on errors. Inspect `git status -sb`, `git rev-parse HEAD` and `sudo journalctl -u uls-web.service -n 40 --no-pager` locally. Keep secrets out of shared logs. A successful rollback still exits nonzero and restores the old updater. Diagnose failures before retrying. An incomplete recovery may require the backup.
