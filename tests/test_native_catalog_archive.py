"""Catalog archive storage checks. Full match reopening uses immutable real packs."""

from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from server.native_catalog_archive import CatalogIdentity, NativeCatalogArchive


def identity(version: int) -> CatalogIdentity:
    return CatalogIdentity(f"{version:064x}", "verified-source", "commander_review", version,
                           "1" * 64, "2" * 64, "3" * 64, "4" * 64, "5" * 64, "compiler-version", 2)


class NativeCatalogArchiveTests(unittest.TestCase):
    def test_other_current_pack_does_not_change_old_archive_entry(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            first, next_version = identity(3), identity(4)
            archive = NativeCatalogArchive(root)
            older_pin = archive.retain(b"approved V3 pack", first)
            current_pin = archive.retain(b"approved V4 pack", next_version)
            self.assertNotEqual(older_pin, current_pin)
            restarted = NativeCatalogArchive(root)
            loaded, pin = restarted.open(first.fingerprint, older_pin, lambda raw: (raw, first))
            self.assertEqual((b"approved V3 pack", older_pin), (loaded, pin))
            self.assertEqual(older_pin, restarted.retain(b"approved V3 pack", first))
            with self.assertRaisesRegex(ValueError, "different archived bytes"):
                restarted.retain(b"changed serialization", first)
            with self.assertRaisesRegex(ValueError, "original verified provenance"):
                restarted.open(first.fingerprint, older_pin,
                               lambda raw: (raw, replace(first, rules_source_sha256="6" * 64)))

    def test_missing_corrupt_and_ambiguous_original_pack_are_denied(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            archive = NativeCatalogArchive(root)
            first = identity(3)
            decode = lambda raw: (raw, first)
            with self.assertRaises(FileNotFoundError):
                archive.open(first.fingerprint, None, decode)
            raw = b"verified old bytes"
            pin = archive.retain(raw, first)
            directory = root / ".native-catalogs" / first.fingerprint
            original = directory / (pin.raw_sha256 + ".pack")
            original.write_bytes(b"tampered bytes")
            with self.assertRaisesRegex(ValueError, "bytes changed"):
                archive.open(first.fingerprint, pin, decode)
            original.write_bytes(raw)
            variant = b"unexpected second pack for the same semantic fingerprint"
            (directory / (sha256(variant).hexdigest() + ".pack")).write_bytes(variant)
            with self.assertRaisesRegex(ValueError, "Multiple pack byte seals"):
                archive.open(first.fingerprint, pin, decode)
