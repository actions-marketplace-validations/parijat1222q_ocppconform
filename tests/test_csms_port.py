"""The standalone CSMS does not die on a port somebody else already holds.

``ocppconform csms`` listened on 9000 and only 9000. A second copy of it, or one running
beside a developer's own station, died with "address already in use" and a traceback - which
says nothing about which of the two happened, and nothing about what to do next. The default
port is a first try now: an explicitly asked-for port that is taken is an error that names it,
and the default one moves to a free port and says where it went.
"""

from __future__ import annotations

import asyncio
import socket
import unittest

from ocppconform.cli import DEFAULT_CSMS_PORT, _start_csms
from ocppconform.csms import CsmsConfig
from ocppconform.ports import free_port


def _occupy(port: int) -> socket.socket:
    """Listen on ``port`` so a bind there fails the way another process's would."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", port))
    sock.listen(1)
    return sock


class CsmsPortTest(unittest.TestCase):
    def test_an_explicit_port_that_is_taken_is_an_error(self) -> None:
        port = free_port()
        sock = _occupy(port)
        try:
            with self.assertRaises(OSError):
                asyncio.run(_start_csms(CsmsConfig(), "127.0.0.1", port))
        finally:
            sock.close()

    def test_the_default_port_is_used_when_it_is_free(self) -> None:
        try:
            probe = _occupy(DEFAULT_CSMS_PORT)
        except OSError:
            self.skipTest(f"{DEFAULT_CSMS_PORT} is held by something else on this machine")
        probe.close()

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

            moved = asyncio.run(main())
        finally:
            sock.close()
        self.assertNotEqual(moved, DEFAULT_CSMS_PORT, "it has to listen somewhere else")
        self.assertGreater(moved, 0, "the port it moved to has to be a real one")


if __name__ == "__main__":
    unittest.main()
