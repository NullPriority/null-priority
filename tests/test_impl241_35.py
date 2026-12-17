"""CR 708.2a–b, 708.10 and 708.12 at the copy and reveal boundaries."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_copy import COPIABLE_ORACLE_FIELD
from quorune.errors import GameRuleError
from quorune.face_down_copy import (
    ANONYMOUS_FACE_DOWN_SOURCE, current_face_down_copy_values, revealed_face_down_characteristics,
)
from quorune.morph import MORPH_FACE_DOWN_ANNOTATION
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.composition_capture import capture_composition_object
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database


class FaceDownLayerTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "face-down-layers.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "morph-rules-cards.json",
            "persistent-public-copy-cards.json", "face-status-copy-cards.json",
        )], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Face-down layers", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def _assert_plain(self, engine, card):
        values = engine._copyable_characteristics(card)
        self.assertEqual(("", "", 0, "Creature", "", "", 2, 2), (
            values["name"], values["mana_cost"], values["mana_value"], values["type_line"],
            values["oracle_text"], values["executable_oracle_text"],
            int(values["power"]), int(values["toughness"]),
        ))
        for key in ("colors", "keywords", "ability_fragments", "produced_mana", "activated_abilities"):
            self.assertEqual([], values[key], key)
        self.assertEqual(ANONYMOUS_FACE_DOWN_SOURCE, values[COPIABLE_ORACLE_FIELD])
        self.assertNotIn(card.oracle_id, json.dumps(values))
        self.assertNotIn(card.printed_name, json.dumps(values))
        return values

    def test_effect_and_manifest_hide_the_same_physical_land(self):
        game = self.session(708_241_01)
        engine = game.engine
        owner = ZoneTransitionOwner(engine)
        land = self.add(engine, "Zoetic Cavern", ref="FIRST")
        other = self.add(engine, "Zoetic Cavern", seat="C", zone="library", ref="SECOND")
        self.assertEqual("Land", engine._copyable_characteristics(land)["type_line"])
        before = game.state.timestamp_sequence
        self.assertTrue(owner.turn_face_down(land))
        self.assertEqual(before + 1, land.zone_timestamp)
        owner.move_card(other.object_id, "battlefield", controller="C", manifest_entry=True)
        first = self._assert_plain(engine, land)
        self.assertEqual(first, self._assert_plain(engine, game.state.cards[other.object_id]))
        before = authoritative_state_hash(game.state)
        self.assertFalse(owner.turn_face_down(land))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(first, engine._copyable_characteristics(land))

    def test_composition_separates_the_physical_record_from_public_copy_values(self):
        game = self.session(708_241_06)
        engine = game.engine
        card = self.add(engine, "Zoetic Cavern", seat="C", ref="COMPONENT")
        self.assertTrue(ZoneTransitionOwner(engine).turn_face_down(card))
        identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        before = authoritative_state_hash(game.state)
        snapshot = capture_composition_object(engine, identity, expected_zone="battlefield")
        self.assertEqual("Zoetic Cavern", snapshot.card_state["printed_name"])
        self.assertEqual(self._assert_plain(engine, card), snapshot.to_dict()["copiable_values"])
        self.assertEqual(before, authoritative_state_hash(game.state))
        # The absent-version codec stored the full effective row for a component.
        game.state.face_down_characteristics_version = None
        historical = capture_composition_object(engine, identity, expected_zone="battlefield")
        self.assertEqual(["C"], historical.to_dict()["copiable_values"]["produced_mana"])

    def test_repeat_does_not_replace_cloak_ward_or_advance_time(self):
        game = self.session(708_241_02)
        engine = game.engine
        owner = ZoneTransitionOwner(engine)
        source = self.add(engine, "Zoetic Cavern", seat="B", zone="library", ref="CLOAKED")
        owner.move_card(source.object_id, "battlefield", controller="B", cloak_entry=True)
        card = game.state.cards[source.object_id]
        before = authoritative_state_hash(game.state)
        stamp = card.zone_timestamp
        values = engine._copyable_characteristics(card)
        self.assertEqual(["Ward {2}"], values["keywords"])
        self.assertEqual(1, len(values["ability_fragments"]))
        identity = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
        snapshot = capture_composition_object(engine, identity, expected_zone="battlefield")
        self.assertEqual(values, snapshot.to_dict()["copiable_values"])
        self.assertFalse(owner.turn_face_down(card))
        self.assertEqual(stamp, card.zone_timestamp)
        self.assertEqual(values, engine._copyable_characteristics(card))
        values["ability_fragments"].clear()
        self.assertEqual(1, len(engine._copyable_characteristics(card)["ability_fragments"]))
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_conflicting_or_forged_status_cannot_be_copied(self):
        game = self.session(708_241_03)
        engine = game.engine
        card = self.add(engine, "Zoetic Cavern")
        self.assertTrue(ZoneTransitionOwner(engine).turn_face_down(card))
        before = authoritative_state_hash(game.state)
        for field, value in (("name", card.printed_name), ("mana_value", False), ("power", 7)):
            with self.subTest(field=field):
                annotations = deepcopy(card.annotations)
                annotations[MORPH_FACE_DOWN_ANNOTATION][field] = value
                with self.assertRaises(GameRuleError):
                    engine._copyable_characteristics(replace(card, annotations=annotations))
        with self.assertRaises(GameRuleError):
            engine._copyable_characteristics(replace(card, annotations={
                **card.annotations, "cloaked_card": {"schema_version": 1},
            }))
        self.assertEqual(before, authoritative_state_hash(game.state))
        game.state.face_down_characteristics_version = None
        self.assertIsNone(current_face_down_copy_values(engine, card))

    def test_masked_recipient_exposes_copied_bear_only_when_turned_up(self):
        game = self.session(708_241_04)
        engine = game.engine
        copy_spell = self.add(engine, "Trial Binding Reflection", zone="hand", ref="COPY")
        expose = self.add(engine, "Trial Expose Reflection", zone="hand", ref="EXPOSE")
        card = self.add(engine, "Zoetic Cavern", seat="B", zone="library", ref="RECIPIENT")
        bear = self.add(engine, "Grizzly Bears", seat="C", ref="MODEL")
        ZoneTransitionOwner(engine).move_card(card.object_id, "battlefield", controller="B", manifest_entry=True)
        card = game.state.cards[card.object_id]
        identity = card.logical_object_id
        self.prepare(game, mana={"C": 5, "U": 2, "R": 1})
        self.checkpoint(game)
        before = self._assert_plain(engine, card)
        action = self.action(game, "A", copy_spell)
        command = {"action_id": action["id"], "pay": "auto", "targets": [card.ref, bear.ref],
                   "reserve": {"C": 1, "R": 1}}
        checkpoint = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertEqual(checkpoint, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        current = game.state.cards[card.object_id]
        self.assertTrue(current.face_down)
        self.assertEqual("Grizzly Bears", current.annotations["copy_overrides"]["name"])
        self.assertEqual(before, self._assert_plain(game.engine, current))
        self.assertEqual("Land", revealed_face_down_characteristics(game.engine, current)["type_line"])
        for seat in "ACD":
            public = json.dumps(game.packet("pilot:" + seat, full=True)["state"])
            self.assertNotIn(card.oracle_id, public)
            self.assertNotIn(card.printed_name, public)
        self.cast(game, "A", game.state.cards[expose.object_id], [current.ref])
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        current = game.state.cards[card.object_id]
        self.assertEqual(identity, current.logical_object_id)
        self.assertFalse(current.face_down)
        self.assertEqual("Zoetic Cavern", current.printed_name)
        for read in (game.engine._copyable_characteristics, game.engine._effective_card_data):
            values = read(current)
            self.assertEqual(("Grizzly Bears", "{1}{G}", "Creature — Bear"), (
                values["name"], values["mana_cost"], values["type_line"],
            ))

    def test_reveal_ignores_growth_and_preserves_live_combat_power(self):
        game = self.session(708_241_05)
        engine = game.engine
        growth = self.add(engine, "Trial Growth Spark", zone="hand", ref="PUMP")
        card = self.add(engine, "Trial Oak Guard", seat="B", ref="SUBJECT")
        self.assertTrue(ZoneTransitionOwner(engine).turn_face_down(card))
        self.prepare(game, mana={"G": 1})
        self.checkpoint(game)
        self.cast(game, "A", growth, [card.ref])
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        engine = game.engine
        current = game.state.cards[card.object_id]
        self.assertEqual(5, engine._numeric_stat(current.object_id, "power"))
        before = authoritative_state_hash(game.state)
        printed = revealed_face_down_characteristics(engine, current)
        self.assertEqual(("Trial Oak Guard", 3, ["G"]), (
            printed["name"], int(printed["power"]), printed["colors"],
        ))
        printed["colors"].clear()
        self.assertEqual(["G"], revealed_face_down_characteristics(engine, current)["colors"])
        self._assert_plain(engine, current)
        self.assertEqual(5, engine._numeric_stat(current.object_id, "power"))
        with self.assertRaises(GameRuleError):
            revealed_face_down_characteristics(engine, card)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(ZoneTransitionOwner(engine).turn_face_up(current, viewers=tuple(engine.seats)))
        with self.assertRaises(GameRuleError):
            revealed_face_down_characteristics(engine, current)
        self.assertEqual(6, engine._numeric_stat(current.object_id, "power"))
