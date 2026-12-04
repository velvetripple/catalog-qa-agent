"""A polite MusicBrainz client.

MusicBrainz allows about one request per second per client and answers 503 when
you go faster, so every request waits its turn and retries with backoff. Every
response is saved to data/mb_cache as gzipped JSON, which means:
  * catalogs only have to be built once, and
  * the demo runs offline: nobody who clones the repo has to hit the API.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import time
from pathlib import Path
from urllib.parse import urlencode

import requests

from .config import MB_BASE, MB_CACHE_DIR, USER_AGENT


class CacheMiss(LookupError):
    """Raised in offline mode when a request is not in the cache."""


class MusicBrainz:
    def __init__(self, cache_dir: Path = MB_CACHE_DIR, offline: bool = False,
                 min_interval: float = 1.1, max_retries: int = 8):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.offline = offline
        self.min_interval = min_interval
        self.max_retries = max_retries
        self._last_request = 0.0
        self._session = requests.Session()
        self._session.headers.update({"User-Agent": USER_AGENT, "Accept": "application/json"})
        self.stats = {"cache_hits": 0, "requests": 0, "retries": 0}

    # ------------------------------------------------------------------ core
    def get(self, path: str, **params) -> dict:
        params = {k: v for k, v in params.items() if v is not None}
        params["fmt"] = "json"
        url = f"{MB_BASE}/{path}?{urlencode(sorted(params.items()))}"
        cache_file = self.cache_dir / (hashlib.sha1(url.encode()).hexdigest()[:20] + ".json.gz")
        if cache_file.exists():
            self.stats["cache_hits"] += 1
            return json.loads(gzip.decompress(cache_file.read_bytes()))["body"]
        if self.offline:
            raise CacheMiss(url)
        body = self._fetch(url)
        payload = json.dumps({"url": url, "body": body}, ensure_ascii=False).encode()
        cache_file.write_bytes(gzip.compress(payload, mtime=0))  # mtime=0 keeps git diffs quiet
        return body

    def _fetch(self, url: str) -> dict:
        delay = 2.0
        for _ in range(self.max_retries):
            wait = self.min_interval - (time.time() - self._last_request)
            if wait > 0:
                time.sleep(wait)
            resp = self._session.get(url, timeout=30)
            self._last_request = time.time()
            self.stats["requests"] += 1
            if resp.status_code in (502, 503, 504):  # rate limited or busy: back off
                self.stats["retries"] += 1
                time.sleep(delay)
                delay = min(delay * 2, 30)
                continue
            resp.raise_for_status()
            return resp.json()
        raise RuntimeError(f"MusicBrainz kept refusing {url}; try again in a few minutes")

    # ------------------------------------------------------------- helpers
    def browse_releases(self, artist_mbid: str) -> list[dict]:
        """Every official album/EP/single release credited to an artist (paged)."""
        releases, offset = [], 0
        while True:
            page = self.get("release", artist=artist_mbid, status="official",
                            type="album|ep|single", inc="artist-credits+release-groups+media",
                            limit=100, offset=offset)
            releases.extend(page.get("releases", []))
            offset += 100
            if offset >= page.get("release-count", 0):
                return releases

    def release_full(self, release_mbid: str) -> dict:
        """One release with its tracks, ISRCs, credits, producers and writers."""
        return self.get(f"release/{release_mbid}",
                        inc="recordings+artist-credits+isrcs+labels+release-groups"
                            "+artist-rels+work-rels+recording-level-rels+work-level-rels")

    def isrc(self, code: str) -> dict:
        """Recordings MusicBrainz knows under an ISRC (used by the consistency check)."""
        return self.get(f"isrc/{code}", inc="artist-credits+releases")
