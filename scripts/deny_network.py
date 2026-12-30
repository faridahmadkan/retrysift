# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Linux test helper. Deny IPv4/IPv6 socket creation in a test process tree."""

import ctypes
import errno
import os
import socket
import sys


class Match(ctypes.Structure):
    _fields_ = [
        ("arg", ctypes.c_uint),
        ("op", ctypes.c_uint),
        ("value", ctypes.c_uint64),
        ("other", ctypes.c_uint64),
    ]


def restrict() -> None:
    sc = ctypes.CDLL("libseccomp.so.2")
    sc.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(sc.seccomp_init(0x7FFF0000))  # SCMP_ACT_ALLOW
    if not ctx:
        raise RuntimeError("libseccomp initialization failed")
    families = (socket.AF_INET, socket.AF_INET6)
    try:
        nr = sc.seccomp_syscall_resolve_name(b"socket")
        for family in families:
            rule = Match(0, 4, family, 0)  # SCMP_CMP_EQ on the address family
            if nr < 0 or sc.seccomp_rule_add_array(
                ctx, 0x00050000 | errno.EPERM, nr, 1, ctypes.byref(rule)
            ):
                raise RuntimeError("libseccomp could not add test rule")
        if sc.seccomp_load(ctx):
            raise RuntimeError("Could not load test restrictions")
    finally:
        sc.seccomp_release(ctx)
    for family in families:
        try:
            socket.socket(family).close()
        except PermissionError:
            continue
        raise RuntimeError("Internet sockets were not denied")


if __name__ == "__main__":
    if len(sys.argv) < 2 or not sys.platform.startswith("linux"):
        raise SystemExit("Linux only. Usage: python scripts/deny_network.py COMMAND [ARGS...]")
    restrict()
    os.execvp(sys.argv[1], sys.argv[1:])
