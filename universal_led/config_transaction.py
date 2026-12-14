"""Small local filesystem primitives for serialized portable configuration writes."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
import tempfile

PENDING = ".portable-restore-pending.json"


@contextmanager
def configuration_lock(directory):
    """Serialize the web service's portable saves, exports and restores.

    No readers in the frame/render loop take this lock. Each replacement is
    atomic; restore recovery runs before the service loads configuration.
    """
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    fd = os.open(root / ".portable-config.lock",
                 os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("Configuration lock is not a regular file")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def require_no_pending_restore(directory):
    marker = Path(directory) / PENDING
    if marker.exists() or marker.is_symlink():
        raise ValueError("A portable restore needs recovery. Restart the scoreboard before editing or exporting settings.")


def read_regular(path, limit):
    """Bound local reads and refuse symlinks, special files and oversized data."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("Configuration must be a regular file")
        if info.st_size > limit:
            raise ValueError("Configuration file exceeds size limit")
        raw = stream.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("Configuration file exceeds size limit")
        return raw


def sync_directory(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def atomic_write(path, data, *, prefix=".portable-"):
    """Durably replace one regular file with owner-only bytes."""
    path = Path(path)
    fd, temporary = tempfile.mkstemp(prefix=prefix, dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        sync_directory(path.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
