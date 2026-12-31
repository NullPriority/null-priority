"""HTTP content negotiation for public browser files and the public starter catalog."""

from __future__ import annotations

from functools import lru_cache
import gzip
from pathlib import Path

from fastapi import HTTPException
from starlette.responses import FileResponse, JSONResponse, Response

_TYPES = {".css": "text/css", ".js": "text/javascript", ".mjs": "text/javascript",
          ".html": "text/html", ".json": "application/json", ".svg": "image/svg+xml",
          ".wasm": "application/wasm", ".txt": "text/plain", ".xml": "application/xml"}
_SUFFIX = {"br": ".br", "gzip": ".gz"}


def preferred_encoding(headers, available) -> str:
    """Honor explicit q=0, wildcard and identity. An absent header keeps raw release probes stable."""
    advertised = headers.get("accept-encoding", "")
    if not advertised:
        return "identity"
    weights = {}
    for part in advertised.lower().split(","):
        name, *params = [p.strip() for p in part.split(";")]
        q = 1.0
        for param in params:
            k, _, v = param.partition("=")
            if k.strip() == "q":
                try:
                    q = float(v)
                except ValueError:
                    q = 0
        weights[name] = q if 0 <= q <= 1 else 0
    best = max(((weights.get(name, weights.get("*", 0)), name == "br", name)
                for name in available), default=(0, False, "identity"))
    if best[0] > 0 and best[0] >= weights.get("identity", 0):
        return best[2]
    if weights.get("identity", 0 if weights.get("*") == 0 else 1) > 0:
        return "identity"
    raise HTTPException(406, "No available content encoding", headers={"Vary": "Accept-Encoding"})


def browser_file(path, request_headers, *, headers=None, stat_result=None, status_code=200):
    """Use only smaller build-time siblings in the same immutable release root."""
    path = Path(path)
    media = _TYPES.get(path.suffix.lower())
    if not media or status_code != 200:
        return FileResponse(path, headers=headers, stat_result=stat_result, status_code=status_code)
    original = stat_result or path.stat()
    response_headers = {**(headers or {}), "Vary": "Accept-Encoding"}
    variants = {}
    if "range" not in request_headers and "accept-encoding" in request_headers:
        for encoding, suffix in _SUFFIX.items():
            other = path.with_name(path.name + suffix)
            try:
                meta = other.stat(follow_symlinks=False)
            except FileNotFoundError:
                continue
            if (not other.is_symlink() and other.is_file() and 0 < meta.st_size < original.st_size
                    and meta.st_mtime_ns >= original.st_mtime_ns):
                variants[encoding] = (other, meta)
    encoding = preferred_encoding(request_headers, variants)
    if encoding == "identity":
        return FileResponse(path, media_type=media, stat_result=original, headers=response_headers)
    chosen, info = variants[encoding]
    response_headers["Content-Encoding"] = encoding
    return FileResponse(chosen, media_type=media, stat_result=info, headers=response_headers)


@lru_cache(maxsize=2)
def _gzip_catalog(data: bytes) -> bytes:
    return gzip.compress(data, compresslevel=6, mtime=0)


def public_catalog(value, request_headers):
    # This endpoint contains only the shipped public lists. Never compress
    # personalized choices, credentials, stream frames or encrypted packs here.
    raw = JSONResponse(value, headers={"Vary": "Accept-Encoding"})
    available = ("gzip",) if len(raw.body) >= 1024 else ()
    if preferred_encoding(request_headers, available) == "gzip":
        return Response(_gzip_catalog(raw.body), media_type="application/json",
                        headers={"Vary": "Accept-Encoding", "Content-Encoding": "gzip"})
    return raw
