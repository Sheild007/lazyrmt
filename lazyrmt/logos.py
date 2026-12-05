"""Icons of streaming sites, fetched from the sites themselves.

Browsers send no cover art for some sites (Chrome sends only the title
"Netflix"), so the media screen would show a blank note. Fetching the site's own
icon at run time, rather than shipping it, keeps trademarked images out of this
public MIT repository. Each site is contacted with a plain page request that
carries nothing about the user.
"""

import os
import re
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from .assets import image_type

TIMEOUT = 5
PAGE_LIMIT = 512 * 1024
ICON_LIMIT = 1024 * 1024
# A failed fetch (offline laptop, site down) is retried, but not every second,
# which is how often the phone asks for the player list.
RETRY_SECONDS = 600
# Some sites refuse the default urllib agent.
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; lazyrmt)"}

LINK = re.compile(r"<link\b[^>]*>", re.I)


def attribute(tag, name):
    found = re.search(rf"""\b{name}\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", tag, re.I)
    return next((g for g in found.groups() if g is not None), "") if found else ""


def icon_candidates(page, base):
    """Icon URLs listed by a page, best first, ending with /favicon.ico.

    Touch icons are tried first because they are around 180 px; an ordinary
    favicon is 16 to 32 px and looks blurry when shown as cover art.
    """
    scored = []
    for tag in LINK.findall(page):
        rel = attribute(tag, "rel").lower().split()
        href = attribute(tag, "href")
        if not href or not ("icon" in rel or "apple-touch-icon" in rel):
            continue
        size = re.match(r"(\d+)x\d+", attribute(tag, "sizes"))
        scored.append(("apple-touch-icon" in rel, int(size[1]) if size else 0, urljoin(base, href)))
    ordered = [url for _, _, url in sorted(scored, key=lambda c: c[:2], reverse=True)]
    return [*ordered, urljoin(base, "/favicon.ico")]


def download(url, limit):
    if urlsplit(url).scheme != "https":
        raise ValueError("only https is fetched")
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=TIMEOUT) as reply:
        return reply.read(limit)


class Logos:
    def __init__(self, assets, directory=None, fetch=download):
        self._assets = assets
        self._fetch = fetch
        base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
        self._directory = Path(directory or Path(base) / "lazyrmt" / "logos")
        self._lock = threading.Lock()
        self._tried = {}  # home page -> time of the last attempt

    def get(self, home):
        """Return the asset URL of a site's icon, or None while it is unavailable.

        Never waits for the network: the fetch runs in a thread and the icon
        appears on a later poll.
        """
        path = self._directory / urlsplit(home).netloc
        if path.is_file():
            return self._assets.url(path)
        with self._lock:
            last = self._tried.get(home)
            if last is not None and time.monotonic() - last < RETRY_SECONDS:
                return None
            self._tried[home] = time.monotonic()
        threading.Thread(target=self._store, args=(home, path), daemon=True).start()
        return None

    def _store(self, home, path):
        try:
            page = self._fetch(home, PAGE_LIMIT).decode("utf-8", "replace")
            for url in icon_candidates(page, home):
                try:
                    data = self._fetch(url, ICON_LIMIT)
                except Exception:
                    continue
                if image_type(data):
                    self._directory.mkdir(parents=True, exist_ok=True)
                    # Written whole, then renamed, so a request never sees half a file.
                    temporary = path.with_suffix(".part")
                    temporary.write_bytes(data)
                    temporary.replace(path)
                    return
        except Exception:
            pass  # offline or blocked; get() tries again after RETRY_SECONDS
