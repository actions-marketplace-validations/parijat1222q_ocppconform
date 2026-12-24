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


if __name__ == "__main__":
    unittest.main()
