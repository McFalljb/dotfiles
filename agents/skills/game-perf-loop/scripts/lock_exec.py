#!/usr/bin/env python3
"""Portable fail-closed file lock wrapper (macOS & Linux).

    lock_exec.py <lock_path> <timeout_s> -- <cmd> [args...]

Acquires an exclusive fcntl.flock lock on <lock_path>, polling with short bounded
backoff up to <timeout_s>. Exits 75 on lock contention/timeout; otherwise exits
with the child command's exact exit code.
"""
import fcntl
import os
import subprocess
import sys
import time


def main():
    if len(sys.argv) < 5 or sys.argv[3] != "--":
        print("usage: lock_exec.py <lock_path> <timeout_s> -- <cmd> [args...]", file=sys.stderr)
        sys.exit(2)
    lock_path = sys.argv[1]
    timeout_s = float(sys.argv[2])
    cmd = sys.argv[4:]

    os.makedirs(os.path.dirname(os.path.abspath(lock_path)), exist_ok=True)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    deadline = time.monotonic() + max(0.0, timeout_s)
    acquired = False
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
            break
        except BlockingIOError:
            if time.monotonic() >= deadline:
                break
            time.sleep(min(0.25, max(0.01, deadline - time.monotonic())))
    if not acquired:
        os.close(fd)
        print(f"lock_exec: contention on {lock_path} after {timeout_s:.1f}s", file=sys.stderr)
        sys.exit(75)
    try:
        p = subprocess.run(cmd)
        sys.exit(p.returncode)
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


if __name__ == "__main__":
    main()
