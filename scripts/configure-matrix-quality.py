"""Prepare Raspberry Pi OS Trixie for Adafruit hardware PWM on next boot."""
import os
from pathlib import Path
import re
import tempfile


def replace_file(path, content):
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(stream.name)
    try:
        with stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def configure(boot, blacklist):
    backup = boot.with_name('config.txt.pre-uls-quality')
    for path in (boot, backup, blacklist):
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f'Unsafe configuration path: {path}')
    original = boot.read_bytes()
    if not original.strip():
        raise ValueError('Empty boot configuration')
    rule = b'# ULS Adafruit HAT PWM\nblacklist snd_bcm2835\n'
    if blacklist.exists() and blacklist.read_bytes() != rule:
        raise ValueError(f'Preserving unexpected settings in {blacklist}. Inspect before retrying.')
    # Disable the stock setting in place. The final global setting also
    # covers images with conditional sections or no explicit audio setting.
    updated = re.sub(rb'(?m)^([ \t]*dtparam[ \t]*=[ \t]*audio=)on(?=[ \t#\r\n]|$)',
                     rb'\1off', original)
    block = b'[all]\n# ULS Adafruit HAT PWM\ndtparam=audio=off\n'
    if not updated.endswith(block):
        updated += (b'' if updated.endswith(b'\n') else b'\n') + block
    if updated != original:
        if not backup.exists():
            replace_file(backup, original)
        replace_file(boot, updated)
    if not blacklist.exists():
        replace_file(blacklist, rule)
    blacklist.chmod(0o644)


if __name__ == '__main__':
    configure(Path('/boot/firmware/config.txt'), Path('/etc/modprobe.d/uls-matrix-quality.conf'))
