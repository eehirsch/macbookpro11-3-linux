"""Lock the trusted pre-login marker without changing its contents."""
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat

OK = Path('/run/mbp113-direct.ok')


def need(condition, reason):
    if not condition:
        raise RuntimeError(reason)


@contextmanager
def exclusive():
    # The boot verifier creates this file. Never create or alter the marker.
    fd = os.open(OK, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(fd)
        need(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022,
             'Untrusted boot confirmation')
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)
