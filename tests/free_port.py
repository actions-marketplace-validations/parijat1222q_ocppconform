"""A port nothing is listening on, for a test that has to name one.

The tests used to name ports by hand (9000, 9001, 9471-9482). Two test processes, or a
suite run beside a developer's own station, then bind the same port and one of them fails
with "address already in use" - a collision that says nothing about the code under test.
Ask the kernel for a free one instead.
"""

from __future__ import annotations

import socket


def free_port() -> int:
    """A TCP port the kernel says is free right now.

    The socket is closed before the caller binds it, so the port is free rather than held;
    that is what a test needs, and the window between the two is a few lines of Python.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
