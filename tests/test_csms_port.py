"""The standalone CSMS does not die on a port somebody else already holds.

``ocppconform csms`` listened on 9000 and only 9000. A second copy of it, or one running
beside a developer's own station, died with "address already in use" and a traceback - which
says nothing about which of the two happened, and nothing about what to do next. The default
port is a first try now: an explicitly asked-for port that is taken is an error that names it,
and the default one moves to a port the kernel assigns and says where it went.

What is deliberately *not* moved: a port the caller named, and a refusal that is a policy
answer rather than a collision (EACCES from SELinux, AppArmor or a container's seccomp
profile). Moving on either would hide the reason the station cannot be reached where it was
told to listen.
"""

from __future__ import annotations

import argparse
import asyncio
import errno
import io
import socket
import unittest
from contextlib import redirect_stderr
from unittest import mock

from ocppconform.cli import DEFAULT_CSMS_PORT, _cmd_csms, _start_csms
from ocppconform.csms import CsmsConfig, MockCSMS


def _occupy(port: int) -> socket.socket:
    """Listen on ``port`` so a bind there fails the way another process's would."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", port))
    sock.listen(1)
    return sock


def _port_is_free(port: int) -> bool:
    try:
        probe = _occupy(port)
    except OSError:
        return False
    probe.close()
    return True


def _args(port: int | None) -> argparse.Namespace:
    return argparse.Namespace(
        host="127.0.0.1",
        port=port,
        boot_status="Accepted",
        interval=300,
        valid_id_token="04A1B2C3D4E5F6",
        wait=0.1,
    )


class CsmsPortTest(unittest.TestCase):
    def test_an_explicit_port_that_is_taken_is_an_error(self) -> None:
        from ocppconform.ports import free_port

        port = free_port()
        sock = _occupy(port)
        try:
            with self.assertRaises(OSError):
                asyncio.run(_start_csms(CsmsConfig(), "127.0.0.1", port))
        finally:
            sock.close()

    def test_the_default_port_is_used_when_it_is_free(self) -> None:
        if not _port_is_free(DEFAULT_CSMS_PORT):
            self.skipTest(f"{DEFAULT_CSMS_PORT} is held by something else on this machine")

        async def main():
            csms = await _start_csms(CsmsConfig(), "127.0.0.1")
            try:
                return csms.port
            finally:
                await csms.stop()

        self.assertEqual(asyncio.run(main()), DEFAULT_CSMS_PORT)

    def test_the_default_port_moves_when_it_is_taken(self) -> None:
        try:
            sock = _occupy(DEFAULT_CSMS_PORT)
        except OSError:
            self.skipTest(f"{DEFAULT_CSMS_PORT} is held by something else on this machine")
        try:
            async def main():
                csms = await _start_csms(CsmsConfig(), "127.0.0.1")
                try:
                    return csms.port
                finally:
                    await csms.stop()

            noise = io.StringIO()
            with redirect_stderr(noise):
                moved = asyncio.run(main())
        finally:
            sock.close()
        self.assertNotEqual(moved, DEFAULT_CSMS_PORT, "it has to listen somewhere else")
        self.assertGreater(moved, 0, "the port it moved to has to be a real one")
        said = noise.getvalue()
        self.assertIn(str(DEFAULT_CSMS_PORT), said, "the notice has to name the port that was taken")
        self.assertIn(str(moved), said, "the notice has to name the port it moved to")

    def test_the_cli_names_the_port_it_could_not_take(self) -> None:
        from ocppconform.ports import free_port

        port = free_port()
        sock = _occupy(port)
        try:
            noise = io.StringIO()
            with redirect_stderr(noise):
                code = asyncio.run(_cmd_csms(_args(port)))
        finally:
            sock.close()
        self.assertEqual(code, 1)
        self.assertIn(f"127.0.0.1:{port}", noise.getvalue())

    def test_an_explicit_port_zero_is_named_as_zero(self) -> None:
        # `args.port or DEFAULT` turned an explicit --port 0 into a message about 9000.
        taken = OSError(errno.EADDRINUSE, "Address already in use")
        noise = io.StringIO()
        with mock.patch.object(MockCSMS, "start", side_effect=taken), redirect_stderr(noise):
            code = asyncio.run(_cmd_csms(_args(0)))
        self.assertEqual(code, 1)
        self.assertIn("127.0.0.1:0", noise.getvalue())

    def test_a_policy_refusal_does_not_move_to_another_port(self) -> None:
        refused = OSError(errno.EACCES, "Permission denied")
        with mock.patch.object(MockCSMS, "start", side_effect=refused):
            with self.assertRaises(OSError):
                asyncio.run(_start_csms(CsmsConfig(), "127.0.0.1"))


if __name__ == "__main__":
    unittest.main()
