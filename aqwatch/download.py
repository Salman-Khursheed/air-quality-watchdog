"""Fetch files safely: retry, check the size, skip when unchanged, never leave half a file."""

import time
from dataclasses import dataclass
from pathlib import Path

import requests

WAITS = (5, 20)  # seconds to wait before the second and third try


class DownloadError(RuntimeError):
    """The file could not be downloaded completely."""


@dataclass(frozen=True)
class DownloadResult:
    path: Path
    etag: str
    bytes: int
    skipped: bool


def etag_file(dest: Path) -> Path:
    return dest.with_name(dest.name + ".etag")


def remote_etag(url: str) -> str:
    """Ask the server which version of the file it has, without downloading it."""
    r = requests.head(url, allow_redirects=True, timeout=60)
    r.raise_for_status()
    return r.headers.get("ETag", "")


def download_file(url: str, dest: Path, expected_min_bytes: int) -> DownloadResult:
    """Download url to dest. The old file stays in place unless the new one is complete."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    known = etag_file(dest).read_text() if dest.exists() and etag_file(dest).exists() else ""
    part = dest.with_name(dest.name + ".part")
    problem = ""
    for attempt in range(1 + len(WAITS)):
        if attempt:
            time.sleep(WAITS[attempt - 1])
        try:
            headers = {"If-None-Match": known} if known else {}
            with requests.get(url, headers=headers, stream=True, timeout=60) as r:
                if r.status_code == 304:
                    return DownloadResult(dest, known, dest.stat().st_size, True)
                r.raise_for_status()
                with open(part, "wb") as f:
                    for block in r.iter_content(1 << 20):
                        f.write(block)
                etag = r.headers.get("ETag", "")
                promised = int(r.headers.get("Content-Length", 0))
                encoded = "Content-Encoding" in r.headers
            size = part.stat().st_size
            if promised and not encoded and size != promised:
                raise OSError(f"got {size} of {promised} bytes")
        except (requests.RequestException, OSError) as e:
            problem = str(e)
            part.unlink(missing_ok=True)
            continue
        if size < expected_min_bytes:
            part.unlink()
            raise DownloadError(
                f"{url} is smaller than expected: {size} bytes, need {expected_min_bytes}"
            )
        part.replace(dest)
        etag_file(dest).write_text(etag)
        return DownloadResult(dest, etag, size, False)
    raise DownloadError(f"Could not download {url} after {1 + len(WAITS)} tries: {problem}")
