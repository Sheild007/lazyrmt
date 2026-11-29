"""Images the phone may download: cover art and application icons.

Only files registered here can be fetched, under random names, so a request
can never choose a path.
"""

import secrets
import threading
from collections import OrderedDict

# Browsers write a new temporary file for every track, so old entries are
# dropped. Far above the number of installed applications.
LIMIT = 500

_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF8", "image/gif"),
    (b"\x00\x00\x01\x00", "image/x-icon"),
)


def image_type(data):
    """Identify an image by content; temporary files have no extension."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    for signature, kind in _SIGNATURES:
        if data.startswith(signature):
            return kind
    # SVG files often begin with a comment or an XML declaration.
    if data.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"<") and b"<svg" in data[:4096]:
        return "image/svg+xml"
    return None


class Assets:
    def __init__(self, limit=LIMIT):
        self._limit = limit
        self._names = OrderedDict()  # path -> name, least recently used first
        self._paths = {}
        # Media players are read in worker threads, one per connected phone.
        self._lock = threading.Lock()

    def url(self, path):
        path = str(path)
        with self._lock:
            name = self._names.get(path)
            if name is None:
                name = secrets.token_urlsafe(12)
                self._names[path] = name
                self._paths[name] = path
                while len(self._names) > self._limit:
                    _, old = self._names.popitem(last=False)
                    del self._paths[old]
            self._names.move_to_end(path)
            return f"/asset/{name}"

    def path(self, name):
        return self._paths.get(name)
