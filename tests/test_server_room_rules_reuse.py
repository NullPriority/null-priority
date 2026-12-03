"""Exact-source rematch reuse with fresh room membership and normal per-game copies."""
import asyncio
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from quorune.deck import DeckDefinition
from quorune.record import database_fingerprint
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession, PreparedSessionRules
from server.room_rules import BROWSER_REVIEW_PROFILE, RoomRulesWarmup


class ColdRoomSeedTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "catalog"
        path.write_bytes(b"synthetic catalog pin")
        self.metadata = {"source": "synthetic-one"}
        self.db = SimpleNamespace(path=path, connection=SimpleNamespace(in_transaction=False),
                                  metadata=lambda: dict(self.metadata))
        self.capabilities = ("registry-one", "evidence-one")
        self.packs = (("pack", "digest-one"),)
        self.enterContext(patch("server.room_rules.current_runtime_capability_fingerprints",
                                side_effect=lambda: self.capabilities))
        self.enterContext(patch.object(SemanticRegistry, "builtin_pack_fingerprints", side_effect=lambda: self.packs))
        self.warmer = RoomRulesWarmup(SimpleNamespace(), self.db)
        self.addAsyncCleanup(self.warmer.close)
        self.deck = DeckDefinition.from_dict({"name": "Synthetic deck", "commanders": [], "entries": [
            {"name": "Synthetic card", "quantity": 1, "board": "mainboard", "tags": []},
        ]})
        self.spec = SimpleNamespace(roster=(("A", "guest-one", "deck-one", 1),), decks={"A": self.deck})
        self.compiles = self.enterContext(patch.object(CommanderSession, "prepare_rules", side_effect=self.build))

    def build(self, db, decks, *, review_profile, submitted_decks):
        names = tuple(tuple(e.name for e in d.entries if e.board in {"mainboard", "commander"})
                      for d in decks.values())
        return PreparedSessionRules(db, database_fingerprint(db)["metadata_hash"], names, review_profile,
                                    self.capabilities, self.packs, SemanticRegistry(include_builtin_packs=False))

    def warm(self):
        return self.warmer._prepare("room-one", "guest-one", self.spec.roster, self.spec, None)

    async def test_new_room_reuses_rules_and_gets_independent_mutable_registries(self):
        seed = self.warm()
        second = SimpleNamespace(roster=(("A", "guest-two", "deck-two", 1),), decks=self.spec.decks)
        copied_seeds = await asyncio.gather(
            self.warmer.for_start("room-two", second), self.warmer.for_start("room-three", second),
        )
        self.assertTrue(all(item is seed for item in copied_seeds))
        self.assertEqual(1, self.compiles.call_count)
        cap = SimpleNamespace(fingerprint=self.capabilities[0], evidence_fingerprint=self.capabilities[1])
        left = seed._copy_for(self.db, second.decks, cap, BROWSER_REVIEW_PROFILE)
        right = seed._copy_for(self.db, second.decks, cap, BROWSER_REVIEW_PROFILE)
        self.assertIsNot(left, right)
        self.assertIsNot(left, seed._semantics)

    async def test_every_runtime_pin_is_rechecked(self):
        self.assertIsNotNone(self.warm())
        spec = self.spec
        for field, change in (("capabilities", ("registry-two", "evidence-one")),
                              ("capabilities", ("registry-one", "evidence-two")),
                              ("capabilities", ("registry-one", None)),
                              ("packs", (("pack", "digest-two"),)),
                              ("metadata", {"source": "synthetic-two"})):
            with self.subTest(field=field, change=change), patch.object(self, field, change):
                self.assertIsNone(await self.warmer.for_start("another-room", spec))
        altered = DeckDefinition.from_dict({**self.deck.to_dict(), "entries":[]})
        self.assertIsNone(await self.warmer.for_start("another-room", SimpleNamespace(roster=spec.roster, decks={"A":altered})))
        with patch.object(self.db.connection, "in_transaction", True):
            self.assertIsNone(await self.warmer.for_start("another-room", spec))
        self.db.path.with_name(self.db.path.name+"-wal").write_bytes(b"uncommitted fixture")
        self.assertIsNone(await self.warmer.for_start("another-room", spec))
        self.assertEqual(1, self.compiles.call_count)

    async def test_submitted_rules_and_changed_rosters_have_their_own_authority(self):
        seed = self.warm()
        checked = object()
        self.warmer.remember_deck("deck-one", checked)
        result = await self.warmer.for_start("another-room", self.spec)
        self.assertIsNot(seed, result)
        self.assertEqual((checked,), self.compiles.call_args.kwargs["submitted_decks"])
        self.assertIsNone(self.warmer._prepare("room-one", "guest-one", (), self.spec, None))
        self.assertEqual(2, self.compiles.call_count)

    async def test_optional_seed_lookup_failure_leaves_ordinary_creation_available(self):
        self.warm()
        with patch("server.room_rules.current_runtime_capability_fingerprints", side_effect=OSError("fixture unavailable")):
            self.assertIsNone(await self.warmer.for_start("another-room", self.spec))

    async def test_transactional_preparation_is_never_retained_for_another_room(self):
        with patch.object(self.db.connection, "in_transaction", True):
            self.assertIsNotNone(self.warm())
        self.assertIsNone(await self.warmer.for_start("another-room", self.spec))

    async def test_catalog_change_during_validation_and_eviction(self):
        first = self.warm()
        original_pin = self.warmer._active_catalog_pin
        with patch("server.room_rules._catalog_file_pin", side_effect=(original_pin, None)):
            self.assertIsNone(await self.warmer.for_start("another-room", self.spec))
        changed_deck = DeckDefinition.from_dict({**self.deck.to_dict(), "entries": []})
        other = SimpleNamespace(roster=(("A", "other-owner", "other-deck", 1),), decks={"A": changed_deck})
        second = self.warmer._prepare("second-room", "other-owner", other.roster, other, None)
        self.assertIsNot(first, second)
        self.assertIsNone(await self.warmer.for_start("another-room", self.spec))
        self.assertIs(second, await self.warmer.for_start("third-room", other))
