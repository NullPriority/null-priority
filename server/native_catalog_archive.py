"""One immutable verified pack per native catalog identity.

The catalog loader supplies typed archive facts. The app binds them to the
save and verifies the same facts again when it resolves an archived pack.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import re
from typing import Callable, TypeVar

from .native_game_history import atomic_bytes


_HASH = re.compile(r"[a-f0-9]{64}")
Catalog = TypeVar("Catalog")


@dataclass(frozen=True, slots=True)
class CatalogIdentity:
    fingerprint: str
    source_revision: str
    profile: str
    schema_version: int
    rules_source_sha256: str
    oracle_source_sha256: str
    rulings_source_sha256: str
    capability_registry_fingerprint: str
    capability_evidence_fingerprint: str
    compiler_version: str
    card_program_schema_version: int

    def __post_init__(self) -> None:
        for digest in (self.fingerprint, self.rules_source_sha256, self.oracle_source_sha256,
                       self.rulings_source_sha256, self.capability_registry_fingerprint,
                       self.capability_evidence_fingerprint):
            if not _HASH.fullmatch(digest):
                raise ValueError("Invalid native catalog provenance")
        if (not self.source_revision or not self.profile or not self.compiler_version
                or any(type(value) is not int or value < 1 for value in (self.schema_version, self.card_program_schema_version))):
            raise ValueError("Native catalog provenance is incomplete")


@dataclass(frozen=True, slots=True)
class CatalogPin:
    identity: CatalogIdentity
    raw_sha256: str

    def __post_init__(self) -> None:
        if not _HASH.fullmatch(self.raw_sha256):
            raise ValueError("Invalid native pack byte seal")

    @classmethod
    def from_saved(cls, raw: object) -> CatalogPin:
        if not isinstance(raw, dict) or set(raw) != {"identity", "raw_sha256"} or not isinstance(raw["identity"], dict):
            raise ValueError("Invalid native catalog pin")
        return cls(CatalogIdentity(**raw["identity"]), raw["raw_sha256"])


class NativeCatalogArchive:
    def __init__(self, root: Path) -> None:
        self._root = root / ".native-catalogs"

    def _directory(self, fingerprint: str) -> Path:
        if not _HASH.fullmatch(fingerprint):
            raise ValueError("Invalid native catalog fingerprint")
        directory = self._root / fingerprint
        if directory.resolve() != directory:
            raise ValueError("The native catalog archive location changed")
        return directory

    def _member(self, fingerprint: str) -> Path | None:
        directory = self._directory(fingerprint)
        candidates = list(directory.glob("*.pack"))
        if len(candidates) > 1:
            raise ValueError("Multiple pack byte seals name the same native catalog")
        if not candidates:
            return None
        [path] = candidates
        if path.resolve() != path or not path.is_file() or not _HASH.fullmatch(path.stem):
            raise ValueError("The native catalog archive member is invalid")
        return path

    def _read(self, member: Path) -> bytes:
        raw = member.read_bytes()
        if sha256(raw).hexdigest() != member.stem:
            raise ValueError("The archived native pack bytes changed")
        return raw

    def retain(self, raw: bytes, identity: CatalogIdentity) -> CatalogPin:
        """Retain an exact pack already accepted by the native loader."""
        pin = CatalogPin(identity, sha256(raw).hexdigest())
        existing = self._member(identity.fingerprint)
        if existing is not None:
            if existing.stem != pin.raw_sha256 or self._read(existing) != raw:
                raise ValueError("The native catalog already has different archived bytes")
            return pin
        path = self._directory(identity.fingerprint) / (pin.raw_sha256 + ".pack")
        atomic_bytes(path, raw)
        # Distinct concurrent byte seals cannot overwrite each other or become an implicit fallback.
        if self._member(identity.fingerprint) != path:
            raise ValueError("The verified native pack was not published")
        return pin

    def open(self, fingerprint: str, expected: CatalogPin | None,
             verify: Callable[[bytes], tuple[Catalog, CatalogIdentity]], *,
             cached: tuple[Catalog, CatalogPin] | None = None) -> tuple[Catalog, CatalogPin]:
        member = self._member(fingerprint)
        if member is None:
            raise FileNotFoundError("The match requires its original approved native catalog")
        if expected is not None and member.stem != expected.raw_sha256:
            raise ValueError("The match requires its original native pack bytes")
        raw = self._read(member)
        if cached is not None and cached[1].raw_sha256 == member.stem:
            catalog, identity = cached[0], cached[1].identity
        else:
            catalog, identity = verify(raw)
        pin = CatalogPin(identity, member.stem)
        if identity.fingerprint != fingerprint or expected is not None and pin != expected:
            raise ValueError("The native catalog does not match the original verified provenance")
        return catalog, pin
