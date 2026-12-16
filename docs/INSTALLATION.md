# Installation and first-run guide

**Supported installation:** Raspberry Pi OS Trixie 64-bit using system-level services. Release-specific acceptance results and remaining checks are recorded in [CHANGELOG](../CHANGELOG.md) and the applicable release checklist. Do not wipe a working scoreboard. The supported installation uses system-level `uls-web.service` and, in physical mode only, `uls-matrix.service`.

These commands install the latest **stable release from `main`**. For acceptance testing use a separately selected candidate branch and a spare card. Choose exactly one mode. [Acceptance checklist](V100-RC-CHECKLIST.md) · [Affected development Pi bootstrap](UPDATER-BOOTSTRAP.md)

## Before a fresh installation or clean-install test

1. Preserve the existing boot card/image. Use a **fresh microSD card** for acceptance testing; keep the known-good installation intact.
2. Record hardware mapping, brightness, and any driver-specific settings from the known-good device. Never publish administrator passwords, API keys, or Wi-Fi credentials.
3. Flash Raspberry Pi OS Lite 64-bit **Trixie** (required; Bookworm is unsupported) and configure SSH and networking using Raspberry Pi Imager.
4. Boot and verify SSH, network connectivity, system clock, and OS version.
5. Clone the stable branch (or the explicitly chosen candidate for testing):

```bash
sudo apt update
sudo apt install -y git
git clone --branch main https://github.com/mcangeli/universal-led-scoreboard.git
cd universal-led-scoreboard
python3 --version
cat /etc/os-release
```

Run the system installer from the checkout as a regular sudo-enabled user. For a Pi with a physical 64×32 HUB75 panel and compatible Adafruit HAT mapping:

```bash
bash scripts/install-system.sh --mode physical --branch main
```

At the wiring prompt, choose **1 — Standard** for an unmodified Adafruit HAT or Bonnet. Choose **2 — Quality** only with the GPIO4–GPIO18 jumper already fitted. Quality selects Adafruit HAT PWM and disables onboard audio. Answer **y** to reboot when prompted. The panel starts after reboot. Reconnect over SSH and run `sudo ulsctl health`.

For browser-only testing without an LED matrix:

```bash
bash scripts/install-system.sh --mode emulator --branch main
```

For a deliberate candidate-branch installation, check out that branch and pass the same name with `--branch BRANCH`; the installer defaults to `main` regardless of the local checkout. For an interrupted installation, verify the original branch/mode first, then repeat the same install command with `--resume`. Resume requires the existing checkout and virtual environment to be present. It preserves existing administrator credentials and guide progress; if password creation was not reached, it prompts for the initial password. If the credential file is empty, nonregular, or a symlink, resume stops for local diagnosis rather than overwriting it. The dedicated hotspot secrets directory remains root-owned.

The installer will prompt for an administrator password (minimum 12 characters), execute the tests, install restricted dashboard restart/update helpers, and enable system services. After installation, the System page provides **Check for Updates** and **Install Update** controls with a persisted update log. Dashboard updates have been validated on the existing Pi 3 installation; fresh-image emulator provisioning has been verified on Raspberry Pi 5, and a fresh physical Pi 3 installation was accepted for v1.0.0 (see the changelog). Additional physical configurations and extended qualification remain to be checked. The physical mode compiles the RGB matrix driver and uses default mapping `adafruit-hat`, brightness `40`, GPIO slowdown `4`. These defaults are hardware-specific and must be checked before physical testing. Keep the panel's power supply disconnected while assembling wiring.

Legacy user-service installation and staged cutover scripts were retired in v0.9 development. Use `scripts/install-system.sh` for fresh installations. Existing system-service installations should use the dashboard updater; older user-service installations require a manual migration plan and backup rather than running retired scripts.

## Quality mode and reboot

The physical installer also accepts `--wiring quality` to skip the wiring question. Standard is the default. Emulator and Standard leave audio untouched. Resume preserves the saved mapping. No separate Adafruit installer is needed. Quality changes the Pi's onboard audio setting and blacklists `snd_bcm2835`. USB audio remains an option. If reboot is deferred, run `sudo reboot` before applying matrix settings.

After reboot, confirm **Physical Matrix Settings → Adafruit HAT PWM** and check that `lsmod | grep snd_bcm2835` prints nothing. If the driver remains loaded, the PWM worker refuses to start. Inspect `sudo journalctl -u uls-matrix.service -n 40` locally.

To reverse the change, stop and disable the matrix service first. Remove the jumper only with power disconnected. Return to the Standard mapping before restarting the panel. Restore the original audio settings from `/boot/firmware/config.txt.pre-uls-quality`, preserving any subsequent boot edits, remove only the ULS-created `/etc/modprobe.d/uls-matrix-quality.conf`, and reboot.

## Known-good deployed layout (existing installations)

| Purpose | Path or service |
| --- | --- |
| Application | `/opt/uls/app` |
| Python environment | `/opt/uls/venv` |
| Settings and credentials | `/etc/uls` |
| Persistent state | `/var/lib/uls` |
| Published framebuffer | `/run/uls/live-frame.ppm` |
| Web service | `uls-web.service` |
| Physical display | `uls-matrix.service` |
| Management command | `/usr/local/bin/ulsctl` |
| Browser dashboard | `http://<pi-host>:8080/` |

**After the initial installation, use System → Software Updates in the dashboard** to check for updates, select a compatible branch, and install updates. The dashboard runs candidate tests and reports progress. Older or divergent branches are deliberately rejected to avoid incompatible downgrades. The following commands are for recovery and diagnosis, not normal administration:

```bash
sudo ulsctl update
sudo ulsctl health
sudo ulsctl status
sudo ulsctl logs
```

The updater fetches and tests candidate code before changing the installed checkout, verifies branch ancestry and required helpers, synchronizes management tools, reconciles the matrix with its saved enabled state, and checks the web endpoint. A failed post-checkout update attempts rollback; early validation failures leave the running installation unchanged. Starting with v0.12.0, rollback verifies the previous branch, commit and clean tree before reinstalling previous helpers. It distinguishes a completed rollback from an incomplete one, and checks the web service and local health endpoint twice. Graceful termination during installation attempts recovery; a sudden power loss or forced termination can still interrupt a software upgrade. If progress reports interruption or incomplete rollback, preserve the update log and check `sudo ulsctl status`, `sudo ulsctl logs` and the installed commit before retrying. Do not force-reset or reinstall on a working card merely to test failure recovery.

## Hardware and acceptance testing

The physical production validation hardware is a Raspberry Pi 3 with a 64×32 HUB75 RGB matrix; the Raspberry Pi 5 is the clean-install development test system. A compatible interface/HAT, separate matrix power supply, and supported `rpi-rgb-led-matrix` driver are required. Never connect or disconnect the panel while powered.

See the changelog for dated hardware acceptance evidence. Physical-driver installation, matrix mapping, 30-second splash, physical output, and any unreported Wi-Fi/update acceptance checks must be verified separately. Record the outcome in `docs/FOUNDATION-RELEASE-CHECKLIST.md`.

Pi 3 has a verified 64×32 deployment and fresh installation; other hardware/matrix combinations remain separate compatibility validation targets. Bookworm is intentionally unsupported.

## Troubleshooting existing installations

```bash
sudo ulsctl status
sudo ulsctl logs
sudo ulsctl restart
sudo ulsctl health
```

If dashboard restart support is absent on an upgraded installation:

```bash
sudo bash /opt/uls/app/scripts/install-dashboard-restart-helper.sh
```

### Internet outages

ULS does not require a working internet connection to publish locally available content. Team-sport scoreboards keep the last-good data in memory during brief provider failures. When no successful refresh has occurred for longer than three configured polling intervals (at least 180 seconds), those cached MLB, NHL, NBA, WNBA, NFL and soccer score pages become ineligible, including any stale LIVE game that would otherwise suppress idle rotation. They remain available for diagnostics; a successful provider refresh automatically restores eligibility. For example, with a 60-second refresh interval a cached score expires after three minutes. The dashboard indicates expired scores. This is a score freshness limit, not a change to normal live-game priority. Motorsport timing continues to use its own snapshot expiry and configured broadcast-delay policy. Standings, news, weather and plugins have their own cache behavior. If no content is eligible, the splash remains available.

To test an internet outage, block WAN access to the development Pi while maintaining LAN access and watch the browser preview/health page. Restore access and confirm the providers update without restarting the service. Do not disconnect a remotely managed Pi from its LAN or deliberately interrupt a software upgrade.

The web interface uses HTTP on the local network. Do not expose it publicly without TLS and appropriate access controls.

## Fresh-card acceptance commands

After the installer finishes:

```bash
sudo ulsctl status
sudo ulsctl health
systemctl is-enabled uls-web.service
systemctl is-enabled uls-matrix.service # physical mode only
```

Open the dashboard, sign in, check **System → Software Updates**, and confirm it reports the installed commit. Restart the Pi and repeat the health check after the 30-second physical splash. Preserve installer and service error output if any step fails. Do not format the known-good card.


## Recovery hotspot provisioning

Fresh installs use SSID `Universal-LED-Setup` and password `ULS-Setup`. This is public. On a trusted LAN, sign in with your installer-created administrator password, follow the setup guide and open **Wi-Fi & Hotspot**. Change the recovery password before depending on it. Use 8–63 printable ASCII characters without quotes, backslashes or surrounding spaces. View reveals the saved password for 15 seconds. Reset restores the public default after confirmation. Change and reset require an inactive hotspot. These controls use the authenticated dashboard over local HTTP. Avoid untrusted networks and screen sharing.

**Without a matrix**, wait for the recovery timer (first check after 90 seconds, then every two minutes). Connected Ethernet or working client Wi-Fi suppresses fallback. When saved networks fail, join the setup SSID using the saved password, stay connected despite the no-internet warning and open the Wi-Fi gateway address on port 8080, usually `http://10.42.0.1:8080/`. Sign in, scan and join your normal network. Reconnect your phone to that LAN. If the password is lost, attach Ethernet and use the authenticated controls, or use the private local command below.

NetworkManager is authoritative. The root-only fallback at `/etc/uls/secrets/hotspot-password` is synchronized on provisioning and password changes. Upgrades retain the existing AP password. To repair an incomplete profile locally after installation, run `sudo bash /opt/uls/app/scripts/provision-hotspot.sh` with the current Wi-Fi helper installed. This does not activate the AP. Keep credentials out of support logs.

### Setup from the physical display

When the dedicated recovery AP is active, the physical 64×32 board interrupts normal content and repeats numbered five-second pages:

1. Join the displayed Wi-Fi SSID (normally `Universal-LED-Setup`).
2. Enter the exact displayed hotspot password, respecting case. Long values are split into rows and numbered pages; read left to right, then top to bottom, with no added spaces. An open-box symbol denotes a literal space.
3. Open the displayed IP address and port in a browser (for example, `http://10.42.0.1:8080/`). Stay connected to the hotspot even if the phone says it has no internet.
4. Sign in with the existing configurator administrator password, open Wi-Fi & Hotspot, scan, and choose your network. The board verifies the new local connection before canceling rollback; the phone may disconnect from the hotspot as expected. Rejoin the new network to access the dashboard. If the connection cannot be verified, rollback retains the previous hotspot.
5. Normal physical rotation resumes after the AP stops. The private snapshot is refreshed every five seconds and expires after 30 seconds if probing stops. A normal LAN connection without internet does not activate the AP.

The board reads the current AP password from NetworkManager, not the original provisioning file. Hotspot password changes must be made with the AP inactive. Only explicit authenticated viewing reveals the password in the dashboard. Previews, the normal framebuffer and diagnostics omit it. The root-owned snapshot is accessible to the matrix driver's local daemon group, not the ULS web account.

For troubleshooting, check `systemctl status universal-led-wifi-maintain.timer universal-led-wifi-display.timer` over Ethernet or locally. Do not copy the private runtime snapshot into a support log. Physical hotspot activation, Wi-Fi scanning from AP mode, and the LED driver's permissions still require Raspberry Pi acceptance testing.

## Portable backup

Release-specific validation and limitations are recorded in the [changelog](../CHANGELOG.md) and [RC checklist](V100-RC-CHECKLIST.md). The default installer branch is `main`; use `--branch` only for deliberate development testing.

The Dashboard maintenance section provides portable configuration backup export and selective import. Archives can be moved between Pi 3 and Pi 5, and export filenames include the source hostname. Imports create a recovery snapshot and require scoreboard services to restart before restored settings are loaded. Hardware configuration, Wi-Fi credentials and administrator credentials are excluded; a portable archive is **not** a complete device image or a software rollback. Protect archives that contain site-specific configuration.

Starting with v0.12.0, portable settings restores record a private, checksummed snapshot and a pending recovery journal before replacing the selected files. The web service restores the original configuration automatically on its next startup if the transaction was interrupted before completion. A successful restore is not undone on startup. Normal portable settings edits and exports are blocked while recovery is pending. If recovery cannot be completed or verified, the web service stops rather than load a partial configuration; the original snapshot and pending journal are retained. Check `sudo journalctl -u uls-web.service -n 80 --no-pager` locally, and do not delete the journal or manually overwrite its snapshot before diagnosing the error. The recovery snapshot is not a device backup and does not include Wi-Fi, administrator or matrix settings. This recovery mechanism assumes a functioning filesystem and cannot repair corrupted storage.


### Test Wi-Fi recovery without a physical matrix

In the configurator, open **Wi-Fi & Hotspot → Recovery Screen Preview**. Choose **Simulate Recovery Display** to cycle through exactly the same renderer with fictional mixed-case, multi-page credentials; no network state is changed. Pause or move between pages to inspect the pixels.

When testing the actual hotspot, choose **Preview Active Hotspot** after signing in over the hotspot (or via an existing Ethernet management connection). It renders the observed SSID and IP, but replaces the password with HIDDEN. It never asks NetworkManager for secrets or reads the private snapshot. Use the already-known hotspot password, or retrieve it from NetworkManager in a private local terminal with `sudo nmcli --show-secrets -g 802-11-wireless-security.psk connection show Universal-LED-Setup`. Avoid logging or sharing that output.

The preview verifies the renderer and observed AP details. A physical board is still needed to verify the LED driver's access to the private snapshot and actual output.


### Automatic matrix dimming

Open **Matrix Settings → Automatic Dimming**. Existing installations remain unchanged until a schedule is enabled, saved and applied.

- **Off:** the normal brightness is used around the clock.
- **Fixed times:** select the local dim and restore times and time zone. Overnight windows cross midnight; a dim time of 22:00 and restore time of 07:00 means dimming from 10 PM until 7 AM. Daylight-saving time follows the selected IANA zone.
- **Sunset to sunrise:** uses the ZIP code or city already saved in **Display → Time & Weather** (even if the weather screen is disabled). No coordinate entry is needed. The first save or preview resolves the location through the existing Open-Meteo geocoder; confirm the returned city/region. The saved coordinates and zone allow offline solar calculations thereafter, including polar day/night. If the weather location changes, save and apply Matrix Settings again to refresh the schedule.

The existing normal brightness is the daytime level. Choose a night level between 1% and the normal level (for example 40% day and 10% night). A schedule never stops the matrix or changes sports, alerts, plugins, weather or Wi-Fi recovery rotation. Save Matrix Settings and Apply Saved Settings once on physical installations; subsequent transitions use the driver's runtime brightness control, including redrawing an unchanged frame, and do not restart the service.

For development or emulator-only systems, choose **Preview Brightness**, optionally with a test date/time. This reports the computed day/night phase, local time and brightness based on the form, without saving or touching physical hardware. It does not simulate the panel's actual luminosity. A real panel is needed to validate physical dimming.
