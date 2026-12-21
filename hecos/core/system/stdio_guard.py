"""
hecos/core/system/stdio_guard.py
Prevents Windows detached/GUI processes or TextIOWrapper replacement from leaving
C file descriptors 1 (stdout) or 2 (stderr) unassigned — which would otherwise allow
native C/C++ libraries (OpenCV, llama.cpp, ffmpeg) to write stderr warnings straight
over newly opened SQLite databases (such as users.db or packages.db).
"""
from __future__ import annotations

import io
import os
import sys

_KEEPALIVE_BUFFERS: list = []


def ensure_safe_stdio_fds(*, reconfigure_utf8: bool = True) -> None:
    """Guarantee C fds 1 and 2 point to valid open descriptors (never an SQLite DB)."""
    for fd_idx, attr in ((1, "stdout"), (2, "stderr")):
        fd_ok = False
        try:
            os.fstat(fd_idx)
            fd_ok = True
        except OSError:
            fd_ok = False

        if not fd_ok:
            try:
                devnull_fd = os.open(os.devnull, os.O_WRONLY)
                if devnull_fd != fd_idx:
                    os.dup2(devnull_fd, fd_idx)
                    os.close(devnull_fd)
            except Exception:
                pass

        stream = getattr(sys, attr, None)
        if stream is None:
            try:
                setattr(
                    sys,
                    attr,
                    open(fd_idx, "w", encoding="utf-8", errors="replace", closefd=False),
                )
            except Exception:
                pass
            continue

        if reconfigure_utf8:
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                try:
                    buf = stream.detach() if hasattr(stream, "detach") else getattr(stream, "buffer", None)
                    if buf is not None:
                        _KEEPALIVE_BUFFERS.append(buf)
                        setattr(
                            sys,
                            attr,
                            io.TextIOWrapper(buf, encoding="utf-8", errors="replace"),
                        )
                except Exception:
                    pass
