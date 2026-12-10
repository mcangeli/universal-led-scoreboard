"""Serialize the root maintenance timer and explicit Wi-Fi control requests."""
from contextlib import contextmanager
import fcntl
import os


@contextmanager
def control_lock(path='/run/uls-wifi-control.lock'):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)
