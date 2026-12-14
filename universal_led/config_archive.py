"""Portable configuration archive foundation.

Export is deliberately allowlisted. Hardware, identity and credentials never
enter a portable archive, even when stored next to application configuration.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
import zlib
from uuid import uuid4
from datetime import datetime, timezone
from pathlib import Path
from .config_transaction import (PENDING, atomic_write, configuration_lock,
                                 read_regular, require_no_pending_restore, sync_directory)

PORTABLE_SECTIONS = (
    "settings", "teams", "nhl_teams", "scoreboard",
    "time_weather", "season_countdown",
)
FORMAT_VERSION = 1
MAX_SECTION_BYTES = 1024 * 1024


def export_portable(directory: str | Path) -> bytes:
    """Return a ZIP containing only approved, validated application JSON files.

    This API does not import, apply, or modify any destination settings.
    """
    root = Path(directory)
    if not root.exists():
        return _export(root)
    with configuration_lock(root):
        require_no_pending_restore(root)
        return _export(root)


def _export(root):
    entries = {}
    for section in PORTABLE_SECTIONS:
        path = root / (section + ".json")
        if path.is_symlink():
            raise ValueError("Refusing symlinked configuration: " + section)
        data = read_regular(path, MAX_SECTION_BYTES)
        if data is None:
            continue
        decoded = json.loads(data)
        if not isinstance(decoded, dict):
            raise ValueError("Configuration section must be an object: " + section)
        entries[section + ".json"] = data
    manifest = {
        "format_version": FORMAT_VERSION,
        "kind": "portable-application-settings",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "sections": {
            name: {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
            for name, data in sorted(entries.items())
        },
        "excluded": ["hardware", "matrix", "network", "authentication", "secrets"],
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
        for name, data in sorted(entries.items()):
            archive.writestr(name, data)
    return buffer.getvalue()


MAX_ARCHIVE_BYTES = 8 * 1024 * 1024


def inspect_portable(archive_bytes: bytes, destination: str | Path) -> dict:
    """Validate an archive and preview differences; never write to destination.

    An archive containing any non-allowlisted file, including hardware settings,
    is rejected instead of quietly discarding the unexpected entry.
    """
    if not isinstance(archive_bytes, bytes) or len(archive_bytes) > MAX_ARCHIVE_BYTES:
        raise ValueError("Invalid or oversized configuration archive")
    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            members = archive.infolist()
            names = [member.filename for member in members]
            if len(names) != len(set(names)):
                raise ValueError("Duplicate archive members")
            allowed = {"manifest.json"} | {section + ".json" for section in PORTABLE_SECTIONS}
            if "manifest.json" not in names or set(names) - allowed:
                raise ValueError("Archive contains unknown or device-specific files")
            if any(member.is_dir() or member.file_size > MAX_SECTION_BYTES or
                   member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or
                   member.flag_bits & 0x1 for member in members):
                raise ValueError("Unsupported archive member")
            manifest = json.loads(archive.read("manifest.json"))
            if not isinstance(manifest, dict) or manifest.get("format_version") != FORMAT_VERSION or (
                manifest.get("kind") != "portable-application-settings"
            ):
                raise ValueError("Unsupported portable archive format")
            sections = manifest.get("sections")
            if not isinstance(sections, dict) or set(sections) != set(names) - {"manifest.json"}:
                raise ValueError("Archive manifest does not match contents")
            destination_root = Path(destination)
            preview = {}
            for name in sorted(sections):
                info = sections[name]
                data = archive.read(name)
                if not isinstance(info, dict) or info.get("bytes") != len(data) or (
                    info.get("sha256") != hashlib.sha256(data).hexdigest()
                ):
                    raise ValueError("Archive checksum mismatch: " + name)
                value = json.loads(data)
                if not isinstance(value, dict):
                    raise ValueError("Invalid configuration section: " + name)
                target = destination_root / name
                if target.is_symlink():
                    raise ValueError("Destination configuration is symlinked: " + name)
                current_bytes = read_regular(target, MAX_SECTION_BYTES)
                current = json.loads(current_bytes) if current_bytes is not None else None
                preview[name.removesuffix(".json")] = {
                    "action": "unchanged" if current == value else ("replace" if current is not None else "add"),
                    "exists_on_destination": current is not None,
                }
            return {
                "format_version": FORMAT_VERSION,
                "sections": preview,
                "hardware_preserved": True,
                "applied": False,
            }
    except (zipfile.BadZipFile, UnicodeDecodeError, KeyError, TypeError, json.JSONDecodeError,
            RuntimeError, NotImplementedError, zlib.error) as exc:
        raise ValueError("Invalid configuration archive") from exc


def validate_portable_sections(archive_bytes: bytes, destination: str | Path) -> dict:
    """Perform schema checks after integrity inspection, without writing files.

    Legacy optional fields are normalized using the application's validators.
    Device-specific settings are never eligible for this operation.
    """
    preview = inspect_portable(archive_bytes, destination)
    from .sport_settings import validate_settings
    from .colors import normalize_team_colors, normalize_scoreboard_colors
    from .nhl_colors import NHL_TEAM_COLORS
    from .time_weather_settings import validate_time_weather
    from .season_countdown_settings import validate as validate_countdown
    validators = {
        "settings": validate_settings,
        "teams": normalize_team_colors,
        "nhl_teams": normalize_team_colors,
        "scoreboard": normalize_scoreboard_colors,
        "time_weather": validate_time_weather,
        "season_countdown": validate_countdown,
    }
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        for section in preview["sections"]:
            value = json.loads(archive.read(section + ".json"))
            validators[section](value)
            if section == "nhl_teams" and set(value) - set(NHL_TEAM_COLORS):
                raise ValueError("Unknown NHL team color keys")
    preview["schema_valid"] = True
    return preview


def _snapshot_metadata(data):
    if data is None:
        return None
    return {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def _private_recovery_directory(root):
    backups = root / "backups"
    if backups.is_symlink():
        raise ValueError("Backup directory cannot be symlinked")
    backups.mkdir(mode=0o700, exist_ok=True)
    recovery = backups / ("portable-restore-" + uuid4().hex)
    recovery.mkdir(mode=0o700, exist_ok=False)
    return recovery


def _load_pending(root):
    raw = read_regular(root / PENDING, 8192)
    if raw is None:
        return None
    journal = json.loads(raw)
    if (not isinstance(journal, dict) or set(journal) != {"version", "recovery", "sections"}
            or type(journal["version"]) is not int or journal["version"] != 1
            or not isinstance(journal["recovery"], str)
            or not re.fullmatch(r"portable-restore-[0-9a-f]{32}", journal["recovery"])):
        raise ValueError("Invalid portable recovery journal")
    sections = journal["sections"]
    if (not isinstance(sections, dict) or not sections or set(sections) - set(PORTABLE_SECTIONS)):
        raise ValueError("Invalid recovery section list")
    recovery = root / "backups" / journal["recovery"]
    if recovery.parent.is_symlink() or recovery.is_symlink() or not recovery.is_dir():
        raise ValueError("Portable recovery snapshot is missing or unsafe")
    # Check every snapshot before touching any destination file.
    originals = {}
    for section, expected in sections.items():
        if expected is not None and (
            not isinstance(expected, dict) or set(expected) != {"bytes", "sha256"}
            or type(expected["bytes"]) is not int or not 0 <= expected["bytes"] <= MAX_SECTION_BYTES
            or not isinstance(expected["sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", expected["sha256"])
        ):
            raise ValueError("Invalid portable recovery snapshot metadata: " + section)
        original = read_regular(recovery / (section + ".json"), MAX_SECTION_BYTES)
        if expected != _snapshot_metadata(original):
            raise ValueError("Portable recovery snapshot checksum mismatch: " + section)
        # A mode/permission change or symlink after interruption needs human
        # review, not blind replacement.
        read_regular(root / (section + ".json"), MAX_SECTION_BYTES)
        originals[section] = original
    return recovery, originals


def _clear_pending(root):
    (root / PENDING).unlink()
    sync_directory(root)


def _recover_pending_locked(root):
    pending = _load_pending(root)
    if pending is None:
        return None
    recovery, originals = pending
    for section, original in originals.items():
        target = root / (section + ".json")
        if original is None:
            target.unlink(missing_ok=True)
            sync_directory(root)
        else:
            atomic_write(target, original, prefix=".portable-rollback-")
        if read_regular(target, MAX_SECTION_BYTES) != original:
            raise OSError("Portable recovery verification failed: " + section)
    _clear_pending(root)
    return str(recovery)


def recover_pending_restore(directory):
    """Recover an interrupted transaction before loading settings at startup.

    Only approved configuration sections may be restored, from a checksummed
    private snapshot. A corrupt journal fails closed and stays available.
    """
    root = Path(directory)
    if not root.exists():
        return None
    with configuration_lock(root):
        return _recover_pending_locked(root)


def restore_portable(archive_bytes: bytes, destination: str | Path, sections: list[str]) -> dict:
    """Durable all-or-nothing restore of selected portable sections.

    Write and sync the complete original snapshot and a pending journal before
    publishing any new file. An ordinary exception rolls back immediately.
    A process/power interruption leaves the journal for startup recovery.
    """
    root = Path(destination)
    if (not isinstance(sections, list) or not sections
            or any(type(section) is not str for section in sections)
            or len(sections) != len(set(sections))):
        raise ValueError("Select one or more distinct sections")
    # Retain the previous no-writes-on-invalid-request behavior.
    preview = validate_portable_sections(archive_bytes, root)
    if any(section not in preview["sections"] for section in sections):
        raise ValueError("Unknown or unapproved restore section")
    with configuration_lock(root):
        require_no_pending_restore(root)
        # Revalidate the current destination once other saves are excluded.
        validate_portable_sections(archive_bytes, root)
        recovery = _private_recovery_directory(root)
        originals = {}
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            for section in sections:
                original = read_regular(root / (section + ".json"), MAX_SECTION_BYTES)
                originals[section] = _snapshot_metadata(original)
                if original is not None:
                    atomic_write(recovery / (section + ".json"), original)
            sync_directory(recovery)
            sync_directory(recovery.parent)
            sync_directory(root)
            journal = {"version": 1, "recovery": recovery.name, "sections": originals}
            atomic_write(root / PENDING, json.dumps(journal).encode("utf-8"))
            try:
                for section in sections:
                    target = root / (section + ".json")
                    payload = archive.read(section + ".json")
                    atomic_write(target, payload)
                    if read_regular(target, MAX_SECTION_BYTES) != payload:
                        raise OSError("Restore verification failed: " + section)
            except Exception:
                # If recovery also fails (for example full disk), leave the
                # journal and snapshot intact; next startup safely retries.
                _recover_pending_locked(root)
                raise
            # The durable removal of the journal is the completion point.
            _clear_pending(root)
    return {"applied": True, "verified": True, "sections": sections,
            "hardware_preserved": True, "restart_required": True,
            "recovery_directory": str(recovery)}
