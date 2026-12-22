import http.server
import threading

import pytest

from aqwatch import download
from aqwatch.download import DownloadError, download_file


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        s = self.server
        s.hits += 1
        if self.headers.get("If-None-Match") == '"v1"':
            self.send_response(304)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("ETag", '"v1"')
        self.send_header("Content-Length", str(len(s.body)))
        self.end_headers()
        broken = s.hits <= s.break_first
        self.wfile.write(s.body[: len(s.body) // 2] if broken else s.body)

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch):
    monkeypatch.setattr(download, "WAITS", (0, 0))
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    s.hits, s.break_first, s.body = 0, 0, b"x" * 5000
    s.url = f"http://127.0.0.1:{s.server_port}/file.bin"
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield s
    s.shutdown()


def test_download_saves_file_and_etag(server, tmp_path):
    r = download_file(server.url, tmp_path / "f.bin", 100)
    assert (r.path.read_bytes(), r.etag, r.bytes, r.skipped) == (server.body, '"v1"', 5000, False)


def test_broken_download_leaves_no_file(server, tmp_path):
    server.break_first = 99
    with pytest.raises(DownloadError):
        download_file(server.url, tmp_path / "f.bin", 100)
    assert server.hits == 3
    assert list(tmp_path.iterdir()) == []


def test_retry_succeeds_after_one_broken_try(server, tmp_path):
    server.break_first = 1
    assert download_file(server.url, tmp_path / "f.bin", 100).bytes == 5000


def test_unchanged_etag_skips(server, tmp_path):
    download_file(server.url, tmp_path / "f.bin", 100)
    assert download_file(server.url, tmp_path / "f.bin", 100).skipped


def test_missing_file_is_fetched_even_if_etag_is_known(server, tmp_path):
    download_file(server.url, tmp_path / "f.bin", 100).path.unlink()
    assert not download_file(server.url, tmp_path / "f.bin", 100).skipped


def test_too_small_raises_and_keeps_old_file(server, tmp_path):
    dest = tmp_path / "f.bin"
    dest.write_bytes(b"old")
    with pytest.raises(DownloadError, match="smaller"):
        download_file(server.url, dest, 10_000)
    assert dest.read_bytes() == b"old"
