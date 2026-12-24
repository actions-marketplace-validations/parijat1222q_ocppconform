"""The suite's own file server: the image a firmware case names, and the upload a case asks for.

A firmware case can only check the statuses a station reports if the image it names really
exists somewhere the station can fetch. These tests pin the server's contract: a registered file
is served byte for byte with its hash, an unregistered path is a 404 the case can tell apart from
"the station never asked", and an upload arrives with the body and headers intact.
"""

from __future__ import annotations

import unittest
import urllib.error
import urllib.request

from ocppconform.filestore import FileServer


class FileServerTest(unittest.TestCase):
    def setUp(self) -> None:
        self.server = FileServer().start()

    def tearDown(self) -> None:
        self.server.stop()

    def test_a_registered_image_is_served_byte_for_byte(self) -> None:
        image = b"OCPPFIRMWARE" * 100
        url = self.server.add("fw.bin", image)
        with urllib.request.urlopen(url, timeout=5) as answer:
            body = answer.read()
            etag = answer.headers.get("ETag")
        self.assertEqual(body, image)
        self.assertEqual(etag, f'"{self.server._files["fw.bin"].sha256}"')
        self.assertEqual(len(self.server.fetches_of("fw.bin")), 1)
        self.assertEqual(self.server.fetches_of("fw.bin")[0].bytes_sent, len(image))

    def test_an_unregistered_path_is_a_404_the_case_can_see(self) -> None:
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(self.server.url("nothing.bin"), timeout=5)
        self.assertEqual(caught.exception.code, 404)
        self.assertEqual(self.server.fetches_of("nothing.bin")[0].status, 404)
        self.assertEqual(self.server.fetches_of("fw.bin"), [])

    def test_an_upload_arrives_with_its_body_and_headers(self) -> None:
        url = self.server.upload_url("diagnostics.txt")
        request = urllib.request.Request(
            url, data=b"log line\n", method="PUT", headers={"Content-Type": "text/plain"}
        )
        with urllib.request.urlopen(request, timeout=5) as answer:
            self.assertEqual(answer.status, 200)
        uploads = self.server.uploads_of("diagnostics.txt")
        self.assertEqual(len(uploads), 1)
        self.assertEqual(uploads[0].body, b"log line\n")
        self.assertEqual(uploads[0].size, 9)
        self.assertEqual(uploads[0].headers.get("content-type"), "text/plain")
        self.assertEqual(uploads[0].method, "PUT")

    def test_two_uploads_are_both_kept_in_order(self) -> None:
        url = self.server.upload_url("log.txt")
        for body in (b"first", b"second"):
            request = urllib.request.Request(url, data=body, method="POST")
            urllib.request.urlopen(request, timeout=5).read()
        self.assertEqual([upload.body for upload in self.server.uploads_of("log.txt")], [b"first", b"second"])

    def test_a_served_image_carries_the_hash_a_case_can_compare(self) -> None:
        url = self.server.add("fw.bin", b"abc")
        self.assertTrue(url.startswith("http://127.0.0.1:"))
        self.assertEqual(self.server._files["fw.bin"].sha256, __import__("hashlib").sha256(b"abc").hexdigest())


class FileServerAddressTest(unittest.TestCase):
    """Where the server listens, and the address a station is told to fetch from.

    A station on another machine cannot reach 127.0.0.1 on this host, so a run against one has
    to name an address that machine can open. The default stays on loopback: nothing is
    reachable from the network unless a run asks for it.
    """

    def test_the_default_binds_loopback_and_advertises_loopback(self) -> None:
        server = FileServer().start()
        try:
            self.assertEqual(server.host, "127.0.0.1")
            self.assertEqual(server._server.server_address[0], "127.0.0.1")
            self.assertEqual(server.advertised_host, "127.0.0.1")
            self.assertTrue(server.on_loopback)
            self.assertTrue(server.url("fw.bin").startswith("http://127.0.0.1:"))
        finally:
            server.stop()

    def test_an_explicit_address_is_honoured_and_is_the_one_a_case_gets(self) -> None:
        try:
            server = FileServer(host="127.0.0.2").start()
        except OSError:
            self.skipTest("this machine cannot bind 127.0.0.2")
        try:
            self.assertEqual(server._server.server_address[0], "127.0.0.2")
            self.assertEqual(server.advertised_host, "127.0.0.2")
            self.assertFalse(server.on_loopback)
            # The URL a case hands the station is built from the configured address, not from
            # a hard-coded 127.0.0.1: a station on the LAN fetches this one.
            self.assertTrue(server.url("fw.bin").startswith("http://127.0.0.2:"))
            self.assertTrue(server.upload_url("log.txt").startswith("http://127.0.0.2:"))
        finally:
            server.stop()

    def test_a_wildcard_bind_advertises_an_address_a_station_can_fetch(self) -> None:
        server = FileServer(host="0.0.0.0", advertise="192.168.1.10").start()
        try:
            self.assertEqual(server._server.server_address[0], "0.0.0.0")
            self.assertEqual(server.advertised_host, "192.168.1.10")
            self.assertEqual(server.url("fw.bin"), f"http://192.168.1.10:{server._server.server_address[1]}/files/fw.bin")
        finally:
            server.stop()

    def test_a_wildcard_bind_never_advertises_the_wildcard(self) -> None:
        # "0.0.0.0" in a URL is not an address a charger can fetch, so the server has to name
        # something else even when nobody told it what to name.
        server = FileServer(host="0.0.0.0").start()
        try:
            self.assertNotIn("0.0.0.0", server.base)
        finally:
            server.stop()


    def test_an_ipv6_address_is_refused_with_a_message_not_a_socket_error(self) -> None:
        for host in ("::", "::1", "fe80::1"):
            with self.assertRaises(ValueError) as caught:
                FileServer(host=host)
            self.assertIn("IPv4 only", str(caught.exception), host)


class FilesHostScopeTest(unittest.TestCase):
    """A setting that is accepted and then ignored is worse than one that is refused."""

    def test_the_address_is_refused_on_a_run_that_serves_no_files(self) -> None:
        from ocppconform.cli import _refuse_files_host_where_it_does_nothing

        # The address is the resolved one, so this holds whether it came from the flag or from
        # run.files_host in a configuration file.
        for protocol in ("2.0.1", "2.1"):
            self.assertEqual(
                _refuse_files_host_where_it_does_nothing("192.168.1.10", protocol), 2, protocol
            )
        self.assertIsNone(_refuse_files_host_where_it_does_nothing("192.168.1.10", "1.6"))
        self.assertIsNone(_refuse_files_host_where_it_does_nothing(None, "2.0.1"))
        self.assertIsNone(
            _refuse_files_host_where_it_does_nothing("127.0.0.1", "2.0.1"),
            "the default is loopback and is not a request for anything",
        )

    def test_a_configuration_file_setting_is_refused_the_same_way(self) -> None:
        import contextlib
        import io
        import tempfile
        from pathlib import Path

        from ocppconform import cli

        with tempfile.TemporaryDirectory() as where:
            path = Path(where) / "ocppconform.toml"
            path.write_text('[run]\nfiles_host = "192.168.1.10"\n')
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                code = cli.main(["run", "--protocol", "2.0.1", "--config", str(path), "--quiet"])
            self.assertEqual(code, 2, err.getvalue())
            self.assertIn("1.6 cases", err.getvalue())


class RunnerFilesHostTest(unittest.TestCase):
    """The run command's address reaches the server the cases get."""

    def test_the_runner_starts_its_file_server_on_the_address_it_was_given(self) -> None:
        import asyncio
        from unittest import mock

        from ocppconform import runner16

        seen: list[str] = []
        real = runner16.FileServer

        def recording(*args, **kwargs):
            seen.append(kwargs.get("host") or (args[0] if args else "127.0.0.1"))
            return real(*args, **kwargs)

        case = [case for case in runner16.register_all() if case.id == "TC_001_CS"][0]
        with mock.patch.object(runner16, "FileServer", recording):
            asyncio.run(runner16.run_case16(case, case_timeout=20, files_host="127.0.0.2"))
        self.assertEqual(seen, ["127.0.0.2"])

    def test_the_run_command_says_so_once_when_the_file_server_is_not_on_loopback(self) -> None:
        import contextlib
        import io

        from ocppconform.cli import _note_files_host

        quiet = io.StringIO()
        with contextlib.redirect_stdout(quiet):
            _note_files_host("127.0.0.1")
            _note_files_host("localhost")
        self.assertEqual(quiet.getvalue(), "")

        loud = io.StringIO()
        with contextlib.redirect_stdout(loud):
            _note_files_host("192.168.1.10")
        line = loud.getvalue()
        self.assertIn("192.168.1.10", line)
        self.assertIn("127.0.0.1", line, "the note says what the default is")
        self.assertEqual(line.count("\n"), 1, "one line, said once")


if __name__ == "__main__":
    unittest.main()
