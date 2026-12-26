"""Atomic local checkpoints for generated, unpublished gallery images."""
from __future__ import annotations

from hashlib import sha256
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from .deck_artwork_media import MAX_ARTWORK_BYTES, clean_artwork_png
from .json_io import compact_json


class DraftCheckpoint:
    """Bind a retry to the exact run, template, recipe, source and predecessor."""

    def __init__(self, database: Path, run: str, template: str, inputs: dict):
        key = compact_json([run, template, inputs], sort_keys=True).encode()
        self.path = database.parent / ".gallery-recovery" / (sha256(key).hexdigest() + ".proof")

    def read(self):
        if not self.path.is_file():
            return None
        with self.path.open("rb") as stream:
            digest = stream.read(32)
            attached = stream.read(1)
            png = stream.read(MAX_ARTWORK_BYTES + 1)
        if attached not in (b"0", b"1") or sha256(attached + png).digest() != digest:
            raise ValueError("Damaged gallery checkpoint")
        return clean_artwork_png(png), attached == b"1"

    def save(self, png, attached=True):
        payload = (b"1" if attached else b"0") + png
        self.path.parent.mkdir(mode=0o700, exist_ok=True)
        with NamedTemporaryFile(dir=self.path.parent, delete=False) as stream:
            temp = Path(stream.name)
            try:
                stream.write(sha256(payload).digest() + payload)
                stream.flush()
                os.fsync(stream.fileno())
            except BaseException:
                stream.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            os.replace(temp, self.path)
        finally:
            temp.unlink(missing_ok=True)

    def discard(self):
        self.path.unlink(missing_ok=True)
