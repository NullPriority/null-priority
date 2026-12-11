"""Scroll of Fate privately chooses one original hand card and manifests it."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.manifest import MANIFEST_HAND_CAPABILITY, is_manifested
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.manifest_shapes import validate_manifest_result_envelope
from scripts.build_test_database import build_fixture_database


CARD = "Scroll of Fate"
COMMANDER = "Generic Bound Commander"


class ScrollOfFateTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "scroll-of-fate.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "scroll-of-fate-cards.json"], database,
        )
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Manifest from hand",
            [DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            [COMMANDER],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    @staticmethod
    def _actions(game):
        return game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]

    def _start_manifest(self, seed, name):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        scroll = self.add(game.engine, CARD, ref="manifest-hand-scroll")
        chosen = self.add(game.engine, name, zone="hand", ref="manifest-hand-chosen")
        unchosen = self.add(game.engine, "Generic Bound Body", zone="hand", ref="manifest-hand-unchosen")
        foreign = self.add(game.engine, "Grizzly Bears", zone="hand", seat="B", ref="manifest-hand-foreign")
        library = self.add(game.engine, "Grizzly Bears", zone="library", ref="manifest-hand-library")
        self.assert_closed(game, scroll)
        self.prepare(game, mana={"W": 1})
        self.checkpoint(game)
        offered, = [row for row in self._actions(game) if row["id"].startswith(f"activate:{scroll.ref}:")]
        result = game.act("pilot:A", {"action_id": offered["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.cards[scroll.object_id].tapped)
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        return game, scroll, chosen, unchosen, foreign, library

    def _choose(self, game, card):
        result = game.act("pilot:A", {"action_id": "choose", "card": card.ref})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        live = game.state.cards[card.object_id]
        self.assertEqual(("battlefield", "A"), (live.zone, live.controller))
        self.assertTrue(live.face_down)
        self.assertTrue(is_manifested(live))
        self.assertEqual((2, 2), (game.engine._numeric_stat(card.object_id, "power"),
                                  game.engine._numeric_stat(card.object_id, "toughness")))

    def test_normal_tap_manifests_a_private_owned_hand_card_and_turns_it_up(self):
        game, _, chosen, unchosen, foreign, library = self._start_manifest(92235861, "Elite Vanguard")
        owner_view = json.dumps(game.packet("pilot:A", full=True))
        self.assertIn(chosen.ref, owner_view)
        self.assertIn(unchosen.ref, owner_view)
        self.assertNotIn(foreign.ref, owner_view)
        for seat in "BCD":
            view = json.dumps(game.packet(f"pilot:{seat}", full=True))
            self.assertNotIn(chosen.ref, view)
            self.assertNotIn(unchosen.ref, view)

        game = self.replay(game, load=True)
        for seat, reference in (("B", chosen.ref), ("A", foreign.ref), ("A", library.ref)):
            before = authoritative_state_hash(game.state)
            result = game.act(f"pilot:{seat}", {"action_id": "choose", "card": reference})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))

        self._choose(game, chosen)
        self.assertEqual("hand", game.state.cards[unchosen.object_id].zone)
        self.assertEqual("library", game.state.cards[library.object_id].zone)
        self.assertNotIn("Elite Vanguard", json.dumps(game.packet("pilot:B", full=True)))
        offered, = [row for row in self._actions(game)
                    if row["id"] == f"turn-face-up:{chosen.ref}:manifest"]
        result = game.act("pilot:A", {"action_id": offered["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.cards[chosen.object_id].face_down)
        self.assertEqual(1, game.engine._numeric_stat(chosen.object_id, "toughness"))
        self.replay(game, load=True)

    def test_noncreature_hand_card_manifests_without_a_printed_turn_up_cost(self):
        game, _, chosen, *_ = self._start_manifest(92235862, "Unsummon")
        self._choose(game, chosen)
        self.assertFalse(any(row["id"] == f"turn-face-up:{chosen.ref}:manifest" for row in self._actions(game)))
        self.replay(game, load=True)

    def test_hand_mode_requires_its_tap_frame_and_native_origin_authority(self):
        game, scroll, chosen, *_ = self._start_manifest(92235863, "Elite Vanguard")
        program, = [row for row in game.engine.semantics.programs_for_oracle(scroll.oracle_id)
                    if row.event == "activate"]
        self.assertIn(MANIFEST_HAND_CAPABILITY, program.capability_dependencies)
        with self.assertRaises(ValueError):
            validate_manifest_result_envelope(replace(program, cost_schema=None))
        deps = tuple(cap for cap in program.capability_dependencies if cap != MANIFEST_HAND_CAPABILITY)
        reduced = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        audit = bind_semantic_program_runtime(reduced, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(audit["strict"])
        with patch("quorune.manifest.face_down_entry_source_zone", side_effect=lambda zone, **_: zone == "library"):
            rejected = game.act("pilot:A", {"action_id": "choose", "card": chosen.ref})
        self.assertFalse(rejected.ok)
        self.assertEqual("hand", game.state.cards[chosen.object_id].zone)
        self._choose(game, chosen)
