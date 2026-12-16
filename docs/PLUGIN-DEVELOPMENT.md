# Building native ULS plugins (API v1, ULS 0.9.0)

This is the **implemented** screen-plugin contract. Plugins are maintained separately from ULS Core. Start with the **existing bundled** [Hello World example](../plugins/hello-world/README.md), then explore the external [Swimming Fish](https://github.com/mcangeli/uls-plugins/tree/main/plugins/swimming-fish) for animation. The bundled example uses the supported legacy JSON manifest; TOML is recommended for new external plugins. Bullpen compatibility was discontinued; convert legacy Bullpen plugins to native ULS instead.

## Directory structure

```text
my-screen/
  uls-plugin.toml
  settings-schema.json
  my_screen.py
  README.md
```

The directory must have the same name as the plugin ID. ULS supports exactly **one** manifest per plugin: recommended `uls-plugin.toml`, or legacy `uls-plugin.json`. Both together are rejected. Do not use `pyproject.toml` as a ULS manifest.

### uls-plugin.toml

```toml
id = "hello-world"
name = "Hello World"
version = "0.1.0"
api_version = 1
capabilities = ["screen"]
entry_point = "hello_world:HelloWorldScreen"
description = "Minimal 64x32 example screen"
```

Fields: `id` (lowercase alphanumeric with optional separators `.`, `_`, `-`, max 100 characters); `name` (nonempty, max 120); `version` (`X.Y.Z` with optional prerelease/build suffix); `api_version` (integer 1); `capabilities` (unique nonempty array of `screen`, `provider`, `dashboard`); `entry_point` (`module:ClassName`); optional `description` (max 1000). Unknown keys are rejected. Manifest size limit is 16 KiB. **Only screen plugins have a supported execution API in 0.9.0.**

### settings-schema.json

```json
{
  "fields": {
    "display_seconds": {
      "type": "integer",
      "default": 12,
      "min": 1,
      "max": 120,
      "label": "Display duration"
    },
    "message": {
      "type": "string",
      "default": "HELLO",
      "label": "Message"
    }
  }
}
```

A screen plugin **must** declare `display_seconds` as an integer, with its schema bounds within 1–3600 seconds. At most 32 fields are supported; field names must be public Python identifiers. Supported types: `integer`, `number`, `boolean`, `string`. Each field requires a correctly typed `default`. Optional properties: numeric `min`/`max`, `choices`, `label`, `description`. Core v0.9.7+ also supports optional `group` (a nonempty section label up to 80 characters). Older cores do not support this property; existing schemas without it are grouped automatically. Display duration and host-owned appearance spacing are always grouped under Display & rotation; calendar override fields appear under Schedule & priority. Unknown fields and out-of-range values fail validation. The schema must be no larger than 16 KiB. ULS stores validated settings **outside** the plugin package, preserving them across updates.

### Example screen class (new external plugin)

```python
from universal_led.display import Framebuffer

class HelloWorldScreen:
    def __init__(self):
        self.message = "HELLO"

    def configure(self, settings):
        self.message = settings.get("message", "HELLO")

    def render(self):
        frame = Framebuffer(64, 32)
        frame.text(self.message[:10].upper(), 2, 12, (255, 200, 80))
        return frame
```

The entry-point class must be constructible without arguments. ULS calls `configure(settings)` if available, then `render()`. Return a `Framebuffer(64, 32)`, not PIL, PNG, PPM or raw bytes. Use `frame.pixel(x, y, (r, g, b))` and `frame.text(text, x, y, color)`. The built-in 5×7 font supports limited uppercase glyphs; unsupported characters raise errors. Keep text inside the 64×32 boundaries.

## Runtime contract and limitations

ULS launches a **new Python subprocess per requested frame**. The worker serializes the framebuffer into exactly **6144 RGB bytes** on stdout. Never print diagnostics to stdout. The default render timeout is **1.5 seconds**. No instance/module state survives across frames. Plugin dependencies are not automatically installed. Network-heavy screens should not fetch data on every render. Starting with v0.9.6, plugins may opt into isolated background refresh and scheduled display overrides (see below). Ordinary plugin screens are suppressed while eligible live games take priority.

Subprocess execution is **not a security sandbox**. Only install plugins from sources you trust. GitHub installs use reviewed commit hashes, and the installer validates package contents, but arbitrary Python can still be dangerous.

## Publish and install

1. Commit the plugin directory to a **public GitHub repository**. Include a README and automated tests.
2. In the ULS dashboard's **Plugin Manager**, review either a repository-root URL (`https://github.com/OWNER/REPO`) or a shared-repository plugin URL (`https://github.com/OWNER/REPO/tree/main/plugins/hello-world`).
3. Check the reviewed ID, version, source and pinned commit; install. **Installation does not automatically enable** a plugin.
4. Enable it, configure its settings, and inspect **Open Board View** during idle rotation.
5. For updates, bump the manifest version, commit, review the new GitHub commit, and update. Enabled state and external settings are preserved. **Disable before uninstalling**.

No Core catalog registration is required. Core updates and external plugin updates are separate operations.

### Official catalog presentation

Plugin packages can optionally contain **preview.png** (64×32, noninterlaced 8-bit RGB, no ancillary chunks, at most 9,000 bytes) and **preview.json** with a category, matching plugin version and short sample label. This sidecar keeps older native manifests/installers compatible. Use synthetic data only. The installed Plugin Manager reads these inert files without importing plugin code. Invalid, absent or stale previews are ignored.

The official plugin repository retains schema-v1 `catalog.json` for older Core versions and publishes a generated schema-v2 `catalog-v2.json` containing the same entries plus bounded base64 presentation data built from the plugin-owned assets. Core caches this in the existing catalog cache, validates images before sending them to the dashboard, and falls back offline. No image URL, arbitrary network request or plugin import is used for browsing. Existing installed packages may use matching official catalog previews until updated normally. Third-party installed plugins can supply the same sidecar; they are not automatically listed in the official catalog.

For maintainers: run `python3 scripts/build-catalog.py` in the official plugin repository after adding/updating a plugin and preview, then commit the generated catalog. Core does not need a new release when a preview changes. Optionally refresh the bundled offline fallback at release time with `python3 scripts/generate-plugin-catalog-previews.py /path/to/reviewed/uls-plugins`. The optional `--render-examples` flag runs the known synthetic renderer fixtures only in a reviewed checkout; never use it on unreviewed code. Catalog version comparisons remain advisory; the pinned-commit review validates the manifest before explicit installation/update.


## Validate before publishing

From a ULS checkout:

```bash
python3 - <<'PY'
from pathlib import Path
from universal_led.plugin_manifest import load_plugin_manifest
from universal_led.plugin_settings_schema import load_settings_schema
package = Path("/path/to/hello-world")
print(load_plugin_manifest(package))
print(load_settings_schema(package))
PY
```

To test the worker, put the plugin in a parent folder containing `hello-world/`:

```bash
python3 -m universal_led.native_plugin_worker \
  /absolute/path/to/parent hello-world \
  '{"display_seconds":12,"message":"HELLO"}' > /tmp/uls-hello.rgb
wc -c /tmp/uls-hello.rgb
```

Expected size: **6144 bytes**. Use the same Python environment as ULS. Add unit tests for 64×32 output, invalid settings, unsupported characters, offline behavior, and failure isolation. Test enable/disable, update, settings preservation, and browser preview on a running Pi.

## Troubleshooting

- **Manifest rejected:** both TOML and JSON present, wrong field types, wrong ID, or manifest exceeds 16 KiB.
- **GitHub review fails:** use a public repository and the supported `/tree/<branch>/plugins/<id>` directory URL.
- **Plugin does not appear:** enable it; check live-game precedence and idle rotation.
- **Worker timeout:** remove slow network requests or expensive work from `render()`.
- **Invalid schema:** declare `display_seconds` and use supported field types.
- **Frame invalid:** return exactly a 64×32 `Framebuffer`, and keep stdout free of logs.

The bundled Hello World uses a static two-line display and does not include a settings schema. The settings example above illustrates a **new external plugin**, not the exact bundled source. See [the actual bundled code](../plugins/hello-world/hello_world.py).

See [installation guide](INSTALLATION.md), [0.9.0 release checklist](V090-RELEASE-CHECKLIST.md), and [external plugin examples](https://github.com/mcangeli/uls-plugins).

## Opt-in scheduled overrides and cached providers (v0.9.6+)

Screen plugins can declare these optional settings in their schema. The host reads
them as data; it never imports the plugin into the configurator.

- `active_month` (integer 1–12), `active_start_day`, `active_end_day` (integers
  1–31, inclusive, same month), `seasonal_enabled` (boolean): when enabled, the
  plugin is eligible only in the configured window.
- `override_enabled` (boolean) and `override_day` (integer 1–31): an explicit
  exclusive override on that date, within the active window, in the board's
  configured timezone. On that day the enabled plugin preempts live sports,
  scoring alerts, and idle content. Multiple eligible overrides rotate fairly.
  Disabling the plugin, ending the date, or failure to render returns to
  normal scheduling. A simulation provider can be previewed outside the window
  but does not take over outside its configured override day.
- `background_refresh_seconds` (integer 30–86400): opts into an independent
  bounded subprocess refresh. Implement `refresh()` on the screen class.
  It must store a validated snapshot atomically and retain last-good data on
  errors. Implement optional `configure_runtime(context)` to receive the
  host timezone and the plugin-specific cache_path outside the code package.
  `render()` must only read the cache, never perform a network request.

The scheduler uses these optional fields only when present; existing plugins
remain unchanged. These features require ULS Core v0.9.6 or newer.

### Optional searchable multi-selection (v0.9.8+)

A string setting may declare `multi_choices` as a list of up to 30 fallback
option strings, instead of `choices`. Its stored value is a comma-separated
list (one or more, up to 100 values); a previous single value is still valid.
An enabled background provider can publish dynamic labels in its normal cache
as `"settings_choices": {"field_name": [{"value": "stable-id", "label": "Name"}]}`.
The configurator reads bounded JSON only; it never imports or runs plugin
code. Previously selected values remain visible even when the catalog is offline.
Screen workers also receive scheduler `elapsed` seconds and an opaque
`appearance` token during fair rotation, allowing persistent, per-appearance
animation without changing host durations or priority.
