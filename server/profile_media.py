"""Private profile media. Never dereference a client-supplied remote URL."""
from __future__ import annotations

import base64
import binascii
from http.client import HTTPSConnection, HTTPException
from io import BytesIO
import re
import ssl
from urllib.parse import urlsplit

from PIL import Image, ImageOps, UnidentifiedImageError


MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_IMAGE_PIXELS = 12_000_000
SIZES = {"avatar": (384, 384), "banner": (1600, 480)}
_INPUT = re.compile(r"data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/]+={0,2})")
_UNUSABLE = "Choose a still JPEG, PNG or WebP image up to 2 MiB and 12 megapixels."


def normalize_image(data: bytes, kind: str, expected_format: str | None = None) -> bytes:
    if kind not in SIZES or not data or len(data) > MAX_IMAGE_BYTES:
        raise ValueError(_UNUSABLE)
    try:
        with Image.open(BytesIO(data), formats=("JPEG", "PNG", "WEBP")) as image:
            if (image.width * image.height > MAX_IMAGE_PIXELS
                    or getattr(image, "n_frames", 1) != 1
                    or (expected_format and image.format != expected_format)):
                raise ValueError(_UNUSABLE)
            image.load()
            corrected = ImageOps.exif_transpose(image).convert("RGBA")
            resized = ImageOps.fit(corrected, SIZES[kind], Image.Resampling.LANCZOS)
            # A fresh pixel buffer carries no source name, EXIF or location metadata.
            pixels = Image.frombytes("RGBA", resized.size, resized.tobytes())
            result = BytesIO()
            pixels.save(result, format="WEBP", quality=87)
            return result.getvalue()
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        raise ValueError(_UNUSABLE) from None


def decode_upload(value: str, kind: str) -> bytes:
    if not isinstance(value, str) or len(value) > 4 * ((MAX_IMAGE_BYTES + 2) // 3) + 32:
        raise ValueError(_UNUSABLE)
    match = _INPUT.fullmatch(value)
    if not match:
        raise ValueError(_UNUSABLE)
    try:
        data = base64.b64decode(match[2], validate=True)
    except (ValueError, binascii.Error):
        raise ValueError(_UNUSABLE) from None
    return normalize_image(data, kind, match[1].upper())


def discord_image(user_id: str, token: object, kind: str) -> str | None:
    if (not re.fullmatch(r"[0-9]{1,20}", user_id) or not isinstance(token, str)
            or not re.fullmatch(r"(?:a_)?[0-9a-f]{32}", token)):
        return None
    namespace, size = {"avatar": ("avatars", 512), "banner": ("banners", 2048)}[kind]
    return f"https://cdn.discordapp.com/{namespace}/{user_id}/{token}.webp?size={size}"


def provider_image(provider: str, url: str, kind: str) -> bytes:
    """Read only a verified provider's first-party HTTPS image, without redirects or auth."""
    if not isinstance(url, str) or not re.fullmatch(r"[!-~]{1,2048}", url) or "\\" in url:
        raise ValueError(_UNUSABLE)
    parsed = urlsplit(url)
    valid = (provider == "discord" and parsed.netloc == "cdn.discordapp.com") or (
        provider == "google" and kind == "avatar" and
        re.fullmatch(r"lh[0-9]{1,2}\.googleusercontent\.com", parsed.netloc)
    )
    if not valid or parsed.scheme != "https" or parsed.fragment or not parsed.path.startswith("/"):
        raise ValueError(_UNUSABLE)
    connection = HTTPSConnection(parsed.netloc, timeout=3, context=ssl.create_default_context())
    try:
        path = parsed.path + (("?" + parsed.query) if parsed.query else "")
        connection.request("GET", path, headers={"Accept": "image/webp,image/png,image/jpeg"})
        with connection.getresponse() as response:
            if response.status != 200 or response.headers.get_content_type() not in (
                "image/jpeg", "image/webp", "image/png"
            ):
                raise ValueError(_UNUSABLE)
            return normalize_image(response.read(MAX_IMAGE_BYTES + 1), kind)
    except (HTTPException, OSError):
        raise ValueError(_UNUSABLE) from None
    finally:
        connection.close()
