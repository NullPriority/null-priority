"""P1 slice W18: Nightmare Unmaking (hand-size power comparison mass exile modal)."""
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.public_zone_moves import (
    PUBLIC_NEGATIVE_POWER_EXILE_VERSION,
    PublicZoneDestination,
    PublicZoneMoveError,
    PublicZoneMoveSetSpec,
    PublicZoneOrigin,
    PublicZoneSeatRelation,
)
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.hand_size_power_exile import (
    FIELD,
    GREATER_THAN,
    LESS_THAN,
    instruction,
    payload_dependencies,
)
from scripts.build_test_database import build_fixture_database


class NightmareUnmakingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-res3p.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/p1-res3p-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "P1 W18 Nightmare Unmaking fixture",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _assert_requires_capability(self, record, capability_id):
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        for entry in raw["capabilities"]:
            if entry["id"] == capability_id:
                entry["status"] = "implemented"
        demoted = CapabilityRegistry(raw)
        demoted.mark_evidence_verified(self.registry.evidence_fingerprint)
        ir = compile_oracle_card(
            record,
            capability_registry=demoted,
            capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir.status, f"should fail closed without {capability_id}")
        self.assertTrue(ir.material_residuals)

    def test_compile_exact_trusted_and_fail_closed(self):
        rec = self.db.lookup("Nightmare Unmaking", fuzzy=False)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        progs = generated_programs(
            self.db,
            rec,
            capability_registry=self.registry,
            capability_profile="commander_review",
            trust_level="trusted",
        )
        self.assertEqual(1, len(progs))
        prog = progs[0]
        self.assertEqual("trusted", prog.trust_level)
        self.assertEqual(
            {"choice.modal.fixed_one", "zone.move.fixed_public_set", "zone.change.destination_replacement"},
            set(prog.capability_dependencies),
        )
        for cap in ("choice.modal.fixed_one", "zone.move.fixed_public_set", "zone.change.destination_replacement"):
            self._assert_requires_capability(rec, cap)

    def test_payload_and_negative_power_spec_validation(self):
        self.assertEqual(
            ("zone.move.fixed_public_set", "zone.change.destination_replacement"),
            payload_dependencies(instruction(GREATER_THAN)),
        )
        self.assertEqual(
            ("zone.move.fixed_public_set", "zone.change.destination_replacement"),
            payload_dependencies(instruction(LESS_THAN)),
        )
        for bad in (
            {**instruction(GREATER_THAN), FIELD: {"schema_version": 2, "comparison": GREATER_THAN}},
            {**instruction(GREATER_THAN), FIELD: {"schema_version": 1, "comparison": "equal"}},
            {**instruction(GREATER_THAN), "extra": 1},
            {**instruction(GREATER_THAN), "source": "$other"},
        ):
            with self.assertRaises(ValueError):
                payload_dependencies(bad)
        with self.assertRaises(ValueError):
            instruction("equal")

        valid_neg = PublicZoneMoveSetSpec(
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
            origin=PublicZoneOrigin.BATTLEFIELD,
            destination=PublicZoneDestination.EXILE,
            seat_relation=PublicZoneSeatRelation.ANY,
            schema_version=PUBLIC_NEGATIVE_POWER_EXILE_VERSION,
        )
        self.assertEqual(valid_neg, PublicZoneMoveSetSpec.from_dict(valid_neg.to_dict()))
        with self.assertRaises(PublicZoneMoveError):
            PublicZoneMoveSetSpec(
                query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                origin=PublicZoneOrigin.BATTLEFIELD,
                destination=PublicZoneDestination.OWNER_HAND,
                seat_relation=PublicZoneSeatRelation.ANY,
                schema_version=PUBLIC_NEGATIVE_POWER_EXILE_VERSION,
            )

    def _clear_hand(self, game, seat="A"):
        player = game.state.players[seat]
        for oid in list(player.zones["hand"]):
            game.engine.move_card(oid, "library", reason="test setup clear hand", log=False)

    def _cast_nightmare(self, game, spell, mode, *, reject_double=True):
        self.priority(game, "A")
        command = {"action_id": f"cast:{spell.ref}", "modes": [mode], "targets": [], "pay": "auto"}
        if reject_double:
            before = authoritative_state_hash(game.state)
            bad = game.act("pilot:A", {**command, "modes": ["mode_1", "mode_2"]})
            self.assertFalse(bad.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def test_mode_1_exiles_creatures_with_power_greater_than_hand_size_and_replays(self):
        game = self.session(18180001)
        self._clear_hand(game, "A")
        spell = self.add(game.engine, "Nightmare Unmaking", zone="hand")
        # Two filler cards remain in hand when Nightmare Unmaking resolves (hand_count == 2).
        self.add(game.engine, "Plains", zone="hand")
        self.add(game.engine, "Swamp", zone="hand")
        zero = self.add(game.engine, "Ornithopter", seat="A")
        equal = self.add(game.engine, "Grizzly Bears", seat="B")
        bigger = self.add(game.engine, "Centaur Courser", seat="B")
        huge = self.add(game.engine, "Hill Giant", seat="A")
        for card in (spell, zero, equal, bigger, huge):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "B": 2})
        self.checkpoint(game)

        self._cast_nightmare(game, spell, "mode_1")
        self.resolve_top(game)

        self.assertEqual("battlefield", game.state.cards[zero.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[equal.object_id].zone)
        self.assertEqual("exile", game.state.cards[bigger.object_id].zone)
        self.assertEqual("exile", game.state.cards[huge.object_id].zone)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_mode_2_exiles_creatures_with_power_less_than_hand_size_and_replays(self):
        game = self.session(18180002)
        self._clear_hand(game, "A")
        spell = self.add(game.engine, "Nightmare Unmaking", zone="hand")
        self.add(game.engine, "Plains", zone="hand")
        self.add(game.engine, "Swamp", zone="hand")
        zero = self.add(game.engine, "Ornithopter", seat="B")
        equal = self.add(game.engine, "Grizzly Bears", seat="A")
        bigger = self.add(game.engine, "Centaur Courser", seat="B")
        for card in (spell, zero, equal, bigger):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "B": 2})
        self.checkpoint(game)

        self._cast_nightmare(game, spell, "mode_2")
        self.resolve_top(game)

        self.assertEqual("exile", game.state.cards[zero.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[equal.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bigger.object_id].zone)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_mode_2_with_empty_hand_exiles_negative_power_only_and_replays(self):
        game = self.session(18180003)
        self._clear_hand(game, "A")
        disfigure = self.add(game.engine, "Disfigure", zone="hand")
        spell = self.add(game.engine, "Nightmare Unmaking", zone="hand")
        # Yoked Ox is 0/4 -> after Disfigure (-2/-2), it is -2/2 (negative power, alive).
        ox = self.add(game.engine, "Yoked Ox", seat="B")
        zero = self.add(game.engine, "Ornithopter", seat="A")
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        for card in (disfigure, spell, ox, zero, bear):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3, "B": 3})
        self.checkpoint(game)

        self.cast_for(game, "A", disfigure, [ox.ref])
        self.resolve_top(game)
        self.assertEqual(-2, game.engine._numeric_stat(ox.object_id, "power"))
        # Hand is now empty except Nightmare Unmaking, so hand_count == 0 on resolution.
        self._cast_nightmare(game, spell, "mode_2")
        self.resolve_top(game)

        self.assertEqual("exile", game.state.cards[ox.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[zero.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))
