"""Images the phone may download: cover art and application icons.

Only files registered here can be fetched, under random names, so a request
can never choose a path.
"""

import secrets
from collections import OrderedDict

# Browsers write a new temporary file for every track, so old entries are
# dropped. Far above the number of installed applications.
LIMIT = 500

_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF8", "image/gif"),
    (b"<svg", "image/svg+xml"),
    (b"<?xml", "image/svg+xml"),
)


def image_type(data):
    """Identify an image by content; temporary files have no extension."""
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    for signature, kind in _SIGNATURES:
        if data.startswith(signature):
            return kind
    return None


class Assets:
    def __init__(self, limit=LIMIT):
        self._limit = limit
        self._names = OrderedDict()  # path -> name, least recently used first
        self._paths = {}

    def url(self, path):
        path = str(path)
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
