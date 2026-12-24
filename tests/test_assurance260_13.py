"""CR 708.2a and 708.3 across private snapshots and live entry listeners."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
import test_bound_effect_programs as bound
import test_entry_keyword_counter_choices as choices
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousObjectIdentity as Identity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_copy import COPIABLE_ORACLE_FIELD
from quorune.face_down_copy import ANONYMOUS_FACE_DOWN_SOURCE
from quorune.permanent_composition import MergePosition
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.composition_merge import prepare_composition_merge
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database


class FaceDownEntryTests(InheritedNativeFixture, unittest.TestCase):
    session = bound.BoundEffectProgramRuntimeTests.session
    add = bound.BoundEffectProgramRuntimeTests.add
    replay = bound.BoundEffectProgramRuntimeTests.replay
    resolve = bound.BoundEffectProgramRuntimeTests.resolve
    checkpoint = bound.BoundEffectProgramRuntimeTests.checkpoint
    ready = bound.BoundEffectProgramRuntimeTests.ready

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "face-down-entry.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "plural-reanimation-cards.json",
            "morph-rules-cards.json", "composed-manifest-cards.json",
            "entry-keyword-counter-choice-cards.json", "announced-populate-cards.json",
        )], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Face-down entry", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def assert_private(self, game, card):
        self.assertIn("A", card.known_to)
        for seat in "BCD":
            public = json.dumps(game.packet("pilot:" + seat, full=True)["state"])
            self.assertNotIn(card.printed_name, public)
            self.assertNotIn(card.oracle_id, public)

    def test_merged_land_snapshot_survives_reload_without_promoting_legacy_mana(self):
        for version, cloak in ((None, False), (1, False), (1, True)):
            with self.subTest(version=version, cloak=cloak):
                game = self.session(70826013)
                engine = game.engine
                game.state.face_down_characteristics_version = version
                owner = ZoneTransitionOwner(engine)
                land = self.add(engine, "Zoetic Cavern", zone="library", ref="TOP")
                owner.move_card(land.object_id, "battlefield", controller="A",
                                manifest_entry=not cloak, cloak_entry=cloak)
                root = game.state.cards[land.object_id]
                bottom = self.add(engine, "Ornithopter", zone="hand", ref="BOTTOM")
                action = self.ready(game, bottom, {"C": 0})
                result = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                stack_ref = next(row.ref for row in game.state.stack if row.card_object_id == bottom.object_id)
                owner.commit_composition_merge(prepare_composition_merge(
                    engine, target=Identity(root.object_id, root.logical_object_id),
                    source=Identity(bottom.object_id, bottom.logical_object_id),
                    stack_ref=stack_ref, position=MergePosition.BOTTOM))
                engine.permissions.invalidate_current()
                game.state.pending_decision = None
                engine._grant_priority("A")
                engine.pump()
                self.checkpoint(game)
                game = self.replay(game, load=True)
                self.assertEqual(version, game.state.face_down_characteristics_version)
                root = game.state.cards[land.object_id]
                self.assertTrue(root.face_down)
                top, buried = root.permanent_composition.parts
                self.assertEqual("Zoetic Cavern", top.card_state["printed_name"])
                self.assertEqual("Ornithopter", buried.card_state["printed_name"])
                saved = top.to_dict()["copiable_values"]
                self.assertEqual(["C"] if version is None else [], saved["produced_mana"])
                self.assert_private(game, root)
                if version == 1:
                    before = authoritative_state_hash(game.state)
                    for values in (saved, game.engine._copyable_characteristics(root)):
                        self.assertEqual(ANONYMOUS_FACE_DOWN_SOURCE, values[COPIABLE_ORACLE_FIELD])
                        self.assertEqual(("", "", 0, "Creature", [], 2, 2), (
                            values["name"], values["mana_cost"], values["mana_value"], values["type_line"],
                            values["colors"], int(values["power"]), int(values["toughness"])))
                        self.assertEqual([], values["produced_mana"])
                        self.assertEqual([], values["activated_abilities"])
                        self.assertEqual(["Ward {2}"] if cloak else [], values["keywords"])
                        self.assertEqual(int(cloak), len(values["ability_fragments"]))
                        self.assertNotIn(land.oracle_id, json.dumps(values))
                        self.assertNotIn(land.printed_name, json.dumps(values))
                    self.assertEqual(before, authoritative_state_hash(game.state))

    def test_manifest_suppresses_only_the_entrants_replacement_or_trigger(self):
        for name, mana in (("Viashino Firstblade", {"C": 1, "R": 1, "W": 1}),
                           ("Flycatcher Giraffid", {"C": 4, "G": 1})):
            for hidden in (False, True):
                with self.subTest(name=name, hidden=hidden):
                    game = self.session(70826014)
                    observer = self.add(game.engine, "Soul Warden", seat="D", ref="WATCH")
                    life = game.state.players["D"].life
                    subject = self.add(game.engine, name, zone="library" if hidden else "hand", ref="SUBJECT")
                    spell = self.add(game.engine, "Soul Summons", zone="hand") if hidden else subject
                    action = self.ready(game, spell, {"C": 1, "W": 1} if hidden else mana)
                    self.checkpoint(game)
                    command = {"action_id": action["id"], "pay": "auto"}
                    before = authoritative_state_hash(game.state)
                    self.assertFalse(game.act("pilot:D", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                    counter = not hidden and name == "Flycatcher Giraffid"
                    if counter:
                        decision = self.resolve(game)
                        self.assertEqual("replacement.order", decision.kind)
                        choices.EntryKeywordCounterChoiceRuntimeTests.choose_counter(self, game, "reach")
                    else:
                        self.resolve_top(game)
                        expected = [observer.object_id]
                        if not hidden:
                            expected.append(subject.object_id)
                        self.assertCountEqual(expected, [row.source_object_id for row in game.state.stack])
                    self.assertIsNone(self.resolve(game))
                    game = self.replay(game, load=True)
                    current = game.state.cards[subject.object_id]
                    self.assertEqual("battlefield", current.zone)
                    self.assertEqual(hidden, current.face_down)
                    self.assertEqual(life + 1, game.state.players["D"].life)
                    self.assertEqual({"reach": 1} if counter else {}, current.counters)
                    if hidden:
                        self.assert_private(game, current)
                        self.assertEqual(2, game.engine._numeric_stat(current.object_id, "power"))
                    elif name == "Viashino Firstblade":
                        self.assertEqual(4, game.engine._numeric_stat(current.object_id, "power"))
