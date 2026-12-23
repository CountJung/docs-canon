"""Local board coordination. Never unlink a lock file while other launchers can open it."""
from contextlib import contextmanager
import errno
import os
from pathlib import Path
import time


def try_lock(stream):
    """Keep the handle open for the lifetime of the operation. Close releases on either OS."""
    stream.seek(0)
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            raise
        return False
    return True


def path_for(identity, name):
    return Path.home().resolve() / ".docs-canon" / "boards" / (identity + "." + name)


def open_lock(path):
    if path.is_symlink() or path.parent.resolve() != path.parent:
        raise ValueError("Unsafe board lock path.")
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    stream = os.fdopen(fd, "r+b", buffering=0)
    if os.fstat(fd).st_nlink != 1:
        stream.close()
        raise ValueError("Unsafe board lock file.")
    return stream


@contextmanager
def hold(identity, name, timeout):
    path = path_for(identity, name)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open_lock(path) as stream:
        deadline = time.monotonic() + timeout
        while not try_lock(stream):
            if time.monotonic() >= deadline:
                raise ValueError("Board already running or starting. Check --board status.")
            time.sleep(.05)
        if name == "server":
            publish(stream, 0)
        yield stream


def publish(stream, port):
    # Byte zero is mandatory-locked on Windows. A zero port means still starting.
    stream.seek(1)
    stream.write(f"{port:05d}".encode("ascii"))


def active_port(identity):
    """Only a live lock owner can advertise a port. Never trust leftover bytes after a crash."""
    path = path_for(identity, "server")
    if not path.exists():
        return None
    with open_lock(path) as stream:
        if try_lock(stream):
            return None
        stream.seek(1)
        value = stream.read(5)
        return int(value) if len(value) == 5 and value.isdigit() and int(value) <= 65535 else 0
