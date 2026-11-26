import hashlib
import http.server
import tempfile
import threading
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from kotoba.build import download


class _State:
    """Estado compartido entre la prueba y el servidor local."""

    def __init__(self):
        self.body = b"first version"
        self.etag = '"v1"'
        self.last_modified = "Thu, 26 Nov 2026 03:30:25 GMT"
        self.status = 200
        self.truncate = False
        self.requests: list[dict] = []


def _make_handler(state: _State):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            state.requests.append(dict(self.headers))
            if state.status != 200:
                self.send_error(state.status)
                return
            if self.headers.get("If-None-Match") == state.etag:
                self.send_response(304)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("ETag", state.etag)
            self.send_header("Last-Modified", state.last_modified)
            declared = len(state.body) + (100 if state.truncate else 0)
            self.send_header("Content-Length", str(declared))
            self.end_headers()
            self.wfile.write(state.body)

        def log_message(self, format, *args):
            pass

    return Handler


class FetchTest(unittest.TestCase):
    def setUp(self):
        self.state = _State()
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self.state))
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        self.thread.start()
        self.addCleanup(self.thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/data/Sample.gz"
        self.directory = Path(tempfile.mkdtemp())
        self.addCleanup(self._remove_directory)

    def _remove_directory(self):
        for item in self.directory.iterdir():
            item.unlink()
        self.directory.rmdir()

    def fetch(self, **options):
        return download.fetch(self.url, self.directory, allow_insecure=True, **options)

    def test_first_download_writes_the_file_and_the_manifest(self):
        result = self.fetch()
        self.assertTrue(result.changed)
        self.assertEqual(result.path, self.directory / "Sample.gz")
        self.assertEqual(result.path.read_bytes(), b"first version")
        manifest = result.manifest
        self.assertEqual(manifest.sha256, hashlib.sha256(b"first version").hexdigest())
        self.assertEqual(manifest.size, len(b"first version"))
        self.assertEqual(manifest.etag, '"v1"')
        self.assertEqual(manifest.last_modified, self.state.last_modified)
        self.assertEqual(manifest.url, self.url)
        self.assertEqual(download.read_manifest(result.path), manifest)

    def test_cached_file_is_reused_without_network(self):
        self.fetch()
        before = len(self.state.requests)
        result = self.fetch()
        self.assertFalse(result.changed)
        self.assertEqual(len(self.state.requests), before)

    def test_refresh_with_unchanged_file_gets_304_and_keeps_the_file(self):
        first = self.fetch()
        result = self.fetch(refresh=True)
        self.assertFalse(result.changed)
        self.assertEqual(result.path.read_bytes(), b"first version")
        self.assertEqual(result.manifest.sha256, first.manifest.sha256)
        self.assertEqual(result.manifest.downloaded_at, first.manifest.downloaded_at)
        conditional = self.state.requests[-1]
        self.assertEqual(conditional.get("If-None-Match"), '"v1"')
        self.assertEqual(conditional.get("If-Modified-Since"), self.state.last_modified)

    def test_refresh_with_new_content_replaces_the_file(self):
        self.fetch()
        self.state.body = b"second version, longer"
        self.state.etag = '"v2"'
        result = self.fetch(refresh=True)
        self.assertTrue(result.changed)
        self.assertEqual(result.path.read_bytes(), b"second version, longer")
        self.assertEqual(result.manifest.etag, '"v2"')
        self.assertEqual(
            result.manifest.sha256, hashlib.sha256(b"second version, longer").hexdigest()
        )

    def test_refresh_without_manifest_downloads_again_unconditionally(self):
        first = self.fetch()
        download.manifest_path(first.path).unlink()
        result = self.fetch(refresh=True)
        self.assertTrue(result.changed)
        self.assertNotIn("If-None-Match", self.state.requests[-1])

    def test_user_agent_is_sent_and_can_be_overridden(self):
        self.fetch()
        self.assertEqual(self.state.requests[-1]["User-Agent"], download.default_user_agent())
        self.fetch(refresh=True, user_agent="custom-client/9")
        self.assertEqual(self.state.requests[-1]["User-Agent"], "custom-client/9")

    def test_http_error_raises_and_leaves_nothing_behind(self):
        self.state.status = 404
        with self.assertRaisesRegex(download.DownloadError, "HTTP 404"):
            self.fetch()
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_truncated_transfer_raises_and_leaves_nothing_behind(self):
        self.state.truncate = True
        with self.assertRaisesRegex(download.DownloadError, "se recibieron .* bytes y se esperaban"):
            self.fetch()
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_failed_refresh_keeps_the_previous_file(self):
        self.fetch()
        self.state.status = 500
        with self.assertRaises(download.DownloadError):
            self.fetch(refresh=True)
        self.assertEqual((self.directory / "Sample.gz").read_bytes(), b"first version")
        self.assertEqual(
            sorted(item.name for item in self.directory.iterdir()), ["Sample.gz", "Sample.gz.json"]
        )

    def test_plain_http_is_rejected_by_default(self):
        with self.assertRaisesRegex(download.DownloadError, "solo se aceptan URLs https"):
            download.fetch(self.url, self.directory)
        self.assertEqual(self.state.requests, [])

    def test_other_schemes_are_rejected_even_when_insecure_is_allowed(self):
        with self.assertRaises(download.DownloadError):
            download.fetch("file:///etc/passwd", self.directory, allow_insecure=True)

    def test_url_without_a_file_name_is_rejected(self):
        with self.assertRaises(download.DownloadError):
            download.fetch("https://example.invalid/", self.directory)

    def test_unreachable_server_raises_download_error(self):
        failure = urllib.error.URLError("connection refused")
        with mock.patch("urllib.request.urlopen", side_effect=failure):
            with self.assertRaisesRegex(download.DownloadError, "connection refused"):
                self.fetch()
        self.assertEqual(list(self.directory.iterdir()), [])

    def test_timeout_raises_download_error(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
            with self.assertRaisesRegex(download.DownloadError, "timed out"):
                self.fetch()

    def test_manifest_of_another_url_is_not_used_for_conditional_requests(self):
        self.fetch()
        other = f"http://127.0.0.1:{self.server.server_address[1]}/other/Sample.gz"
        result = download.fetch(other, self.directory, allow_insecure=True, refresh=True)
        self.assertTrue(result.changed)
        self.assertNotIn("If-None-Match", self.state.requests[-1])

    def test_corrupt_manifest_is_treated_as_missing(self):
        first = self.fetch()
        download.manifest_path(first.path).write_text("{not json", encoding="utf-8")
        self.assertIsNone(download.read_manifest(first.path))
        result = self.fetch()
        self.assertTrue(result.changed)


if __name__ == "__main__":
    unittest.main()
