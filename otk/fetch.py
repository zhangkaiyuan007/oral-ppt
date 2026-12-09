"""Polite HTTP: per-host rate limit, on-disk HTML cache, curl fallback."""
import hashlib
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from . import CACHE

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0 Safari/537.36 oral-talks-research/0.1"
MIN_INTERVAL = 1.5  # seconds between request *starts* to the same host (thread-safe)
_next_slot: dict[str, float] = {}
_lock = threading.Lock()


def _wait(host: str, min_interval: float) -> None:
    with _lock:
        now = time.monotonic()
        slot = max(now, _next_slot.get(host, 0.0))
        _next_slot[host] = slot + min_interval
    if slot > now:
        time.sleep(slot - now)


def _curl(url: str, dest: Path | None, timeout: int) -> bytes:
    cmd = ["curl", "-sSL", "--fail", "--http1.1", "-A", UA, "-m", str(timeout), url]
    if dest is not None:
        cmd[1:1] = ["-o", str(dest)]
    out = subprocess.run(cmd, capture_output=True, timeout=timeout + 10)
    if out.returncode != 0:
        raise RuntimeError(f"curl {out.returncode}: {out.stderr.decode(errors='replace').strip()[:200]}")
    return out.stdout


def get(url: str, *, cache: bool = True, min_interval: float = MIN_INTERVAL,
        retries: int = 3, timeout: int = 60) -> str:
    """GET a text page. Cached forever under data/cache unless cache=False."""
    key = hashlib.sha1(url.encode()).hexdigest()
    path = CACHE / f"{key}.html"
    if cache and path.exists():
        return path.read_text(encoding="utf-8", errors="replace")
    host = urlparse(url).netloc
    err: Exception | None = None
    for attempt in range(retries):
        _wait(host, min_interval)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                body = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                raise
            err = e
        except Exception as e:  # TLS / network: try curl once per attempt
            err = e
            try:
                body = _curl(url, None, timeout)
                break
            except Exception as e2:
                err = e2
        time.sleep(2 ** attempt)
    else:
        raise RuntimeError(f"GET failed {url}: {err}")
    text = body.decode("utf-8", errors="replace")
    if cache:
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return text


def download(url: str, dest: Path, *, min_interval: float = MIN_INTERVAL,
             retries: int = 3, timeout: int = 900) -> Path:
    """Download a binary file to dest (skip if it already exists and is non-empty)."""
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    host = urlparse(url).netloc
    err: Exception | None = None
    for attempt in range(retries):
        _wait(host, min_interval)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout) as r, open(tmp, "wb") as f:
                shutil.copyfileobj(r, f)
                want = r.headers.get("Content-Length")
            if want and tmp.stat().st_size != int(want):   # server hung up early: retry, never keep a torso
                raise RuntimeError(f"short read {tmp.stat().st_size}/{want}")
            tmp.rename(dest)
            return dest
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                raise
            err = e
        except Exception as e:
            err = e
            try:
                _curl(url, tmp, timeout)
                tmp.rename(dest)
                return dest
            except Exception as e2:
                err = e2
        time.sleep(2 ** attempt)
    tmp.unlink(missing_ok=True)
    raise RuntimeError(f"download failed {url}: {err}")
