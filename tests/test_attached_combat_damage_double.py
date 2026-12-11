"""The Aura doubles combat damage from its exact current enchanted creature."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.semantic_runtime.damage_replacements import (
    ATTACHED_COMBAT_DOUBLE_CAPABILITY, AttachedCombatDamageDoubleHandler,
)
from scripts.build_test_database import build_fixture_database


class SoundOfDrumsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "sound-of-drums.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json", fixtures / "sound-of-drums-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Drums", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_drums_double_only_the_live_enchanted_creatures_combat_damage(self):
        session = self.session(601442)
        aura = self.add(session.engine, "The Sound of Drums", zone="hand")
        creature = self.add(session.engine, "Goblin Piker")
        creature.acquired_control_turn_count = -1
        companion = self.add(session.engine, "Grizzly Bears")
        companion.acquired_control_turn_count = -1
        wall = self.add(session.engine, "Wall of Omens", seat="D")
        fight = self.add(session.engine, "Prey Upon", zone="hand")
        self.assert_closed(session, aura)
        self.prepare(session, mana={"C": 2, "R": 1, "G": 1})
        self.checkpoint(session)
        self.cast_for(session, "A", aura, [creature.ref], reserve={"G": 1})
        self.resolve_top(session)
        self.assertEqual(creature.object_id, session.state.cards[aura.object_id].attached_to)
        self.cast_for(session, "A", fight, [creature.ref, wall.ref])
        self.resolve_top(session)
        self.assertEqual(2, session.state.cards[wall.object_id].marked_damage)
        self.attack(session, [(creature, "B"), (companion, "C")])
        session = self.replay(session, load=True)
        self.until(session, lambda game: game.state.players["B"].life != 40)
        self.assertEqual((36, 38), tuple(session.state.players[seat].life for seat in "BC"))
        self.replay(session, load=True)

    def test_defending_player_orders_drums_and_torbran_and_replays(self):
        for drums_first in (True, False):
            with self.subTest(drums_first=drums_first):
                session = self.session(601460 + drums_first)
                aura = self.add(session.engine, "The Sound of Drums", zone="hand")
                creature = self.add(session.engine, "Goblin Piker")
                creature.acquired_control_turn_count = -1
                torbran = self.add(session.engine, "Torbran, Thane of Red Fell")
                self.assert_closed(session, aura)
                self.assert_closed(session, torbran)
                self.prepare(session, mana={"C": 2, "R": 1})
                self.checkpoint(session)
                self.cast_for(session, "A", aura, [creature.ref])
                self.resolve_top(session)
                self.attack(session, [(creature, "B")])
                self.until(session, lambda game: game.state.pending_decision is not None
                           and game.state.pending_decision.kind == "replacement.order")
                self.assertEqual(["B"], session.state.pending_decision.actors)
                self.assertEqual(40, session.state.players["B"].life)
                options = session.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
                self.assertEqual(2, len(options))
                selected, = (row["id"] for row in options
                             if row["label"].startswith((aura if drums_first else torbran).ref + ":"))
                command = {"action_id": "choose", "replacement": selected}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", command).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                session = self.replay(session, load=True)
                result = session.act("pilot:B", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(34 if drums_first else 32, session.state.players["B"].life)
                self.replay(session, load=True)

    def test_drums_require_closed_attachment_and_replacement_dependencies(self):
        card = self.db.by_oracle_id("0afcc646-cb34-4c0e-b3f5-4115ad4faa8e")
        options = {"capability_profile": "commander_review"}
        exact = compile_oracle_card(card, capability_registry=self.registry, **options)
        self.assertEqual("exact", exact.status, exact.material_residuals)
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_bytes())
        raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != ATTACHED_COMBAT_DOUBLE_CAPABILITY]
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        result = compile_oracle_card(card, capability_registry=withheld, **options)
        self.assertNotEqual("exact", result.status)

    def test_drums_replacement_withdrawal_is_killed(self):
        test = type(self)("test_drums_double_only_the_live_enchanted_creatures_combat_damage")
        with patch.object(AttachedCombatDamageDoubleHandler, "lower", return_value=()):
            result = test.run()
        self.assertEqual(1, len(result.failures), result.errors)
        self.assertFalse(result.errors)
