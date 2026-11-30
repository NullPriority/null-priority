"""Druid Class's paid levels and recipient-owned live land stats through native replay."""
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import static_component_keys
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.granted_land_animation import (
    GRANT_TEMPLATE, PARENT_TEMPLATE, granted_land_program_dependencies,
)
from quorune.semantic_runtime.action_permissions import additional_land_play_permission_slots
from scripts.build_test_database import build_fixture_database


class DruidClassLandAnimationTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        root = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        base = json.loads((fixtures / "bound-effect-program-cards.json").read_bytes())
        wanted = {"Generic Bound Commander", "Generic Bound Plains"}
        base["cards"] = [row for row in base["cards"] if row["name"] in wanted]
        base["rulings"] = []
        basic = root / "basic.json"
        basic.write_text(json.dumps(base), encoding="utf-8")
        db_path = root / "druid-class.sqlite3"
        build_fixture_database([basic, fixtures / "druid-class-land-animation-cards.json"], db_path)
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Druid Class", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @staticmethod
    def current(game, card):
        return game.state.cards[card.object_id]

    def accept(self, game, actor, command):
        result = game.act("pilot:" + actor, command)
        self.assertTrue(result.ok, result.summary)

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + actor, command)
        self.assertFalse(result.ok, result.summary)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def prepare_levels(self, game, **other_mana):
        self.prepare(game, mana={"C": 24, "G": 6, **other_mana})
        game.state.players["B"].mana_pool.update({"C": 2, "U": 2, "W": 1})
        self.checkpoint(game)

    def level_up(self, game, source, level):
        self.priority(game, "A")
        source = self.current(game, source)
        ability, = [value for value in game.engine._activated_abilities(source) if value.effect_text == f"Level {level}"]
        self.accept(game, "A", {"action_id": f"activate:{source.ref}:{ability.ability_id}"})

    def choose_animation(self, game, source, land):
        self.level_up(game, source, 3)
        self.assertEqual(2, self.current(game, source).class_level)
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.target", ["A"]), (pending.kind, pending.actors))
        self.assertEqual(3, self.current(game, source).class_level)
        self.target(game, "A", (land.ref,))
        trigger, = game.state.stack
        self.assertEqual(("triggered_ability", source.object_id, [land.ref]),
                         (trigger.kind, trigger.source_object_id, trigger.targets))
        return trigger

    def finish(self, game):
        while (decision := self.resolve(game)) is not None:
            self.assertEqual("trigger.order", decision.kind)
            actor, = decision.actors
            offered = game.packet("pilot:" + actor, full=True)["decision"]["ctx"]["triggers"]
            self.accept(game, actor, {"action_id": "order", "triggers": [row["id"] for row in offered]})

    def play(self, game, land):
        self.priority(game, "A")
        self.accept(game, "A", {"action_id": "play-land:" + land.ref})
        self.finish(game)

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def fragments(self, game, card):
        abilities = game.engine._effective_card_data(self.current(game, card))["ability_fragments"]
        return static_component_keys(abilities)

    def test_native_paid_levels_preserve_landfall_and_additive_play_quota(self):
        game = self.session(158001)
        first = self.add(game.engine, "Druid Class", ref="original-class")
        second = self.add(game.engine, "Druid Class", ref="second-class")
        land = self.add(game.engine, "Forest")
        hand = [self.add(game.engine, "Plains", zone="hand", ref=f"hand-land-{index}") for index in range(4)]
        self.assert_closed(game, first)
        self.prepare_levels(game)
        life = game.state.players["A"].life
        self.assertFalse(additional_land_play_permission_slots(game.engine, "A"))
        self.play(game, hand[0])
        self.assertEqual(life + 2, game.state.players["A"].life)
        self.priority(game, "A")
        self.reject(game, "A", {"action_id": "play-land:" + hand[1].ref})
        for number, source in enumerate((first, second), start=1):
            self.level_up(game, source, 2)
            self.finish(game)
            self.assertEqual(number, len(additional_land_play_permission_slots(game.engine, "A")))
        self.choose_animation(game, first, land)
        self.finish(game)
        self.assertEqual(2, len(additional_land_play_permission_slots(game.engine, "A")))
        self.play(game, hand[1])
        self.play(game, hand[2])
        self.assertEqual((4, 4), self.stats(game, land))
        self.assertEqual(life + 6, game.state.players["A"].life)
        self.priority(game, "A")
        self.reject(game, "A", {"action_id": "play-land:" + hand[3].ref})
        self.assertEqual((3, 2), (self.current(game, first).class_level, self.current(game, second).class_level))
        self.replay(game, load=True)

    def test_original_level_trigger_survives_class_departure_and_tracks_land_control(self):
        game = self.session(158002)
        source = self.add(game.engine, "Druid Class")
        land = self.add(game.engine, "Forest")
        self.add(game.engine, "Plains")
        self.add(game.engine, "Island")
        self.add(game.engine, "Island", seat="B", ref="new-controller-land")
        disenchant = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        donate = self.add(game.engine, "Harmless Offering", zone="hand")
        future = self.add(game.engine, "Forest", zone="hand", ref="extra-future-land")
        self.assert_closed(game, source)
        self.prepare_levels(game, R=1)
        self.level_up(game, source, 2)
        self.finish(game)
        trigger = self.choose_animation(game, source, land)
        game = self.replay(game, load=True)
        self.cast_for(game, "B", disenchant, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", self.current(game, source).zone)
        self.assertEqual([trigger.ref], [item.ref for item in game.state.stack])
        self.finish(game)
        original = self.current(game, land).logical_object_id
        self.assertEqual((3, 3), self.stats(game, land))
        self.assertTrue({"land", "creature"} <= set(game.engine._effective_type_parts(self.current(game, land))[0]))
        self.assertIn("haste", game.engine._combat_keywords(self.current(game, land)))
        self.assertEqual((), additional_land_play_permission_slots(game.engine, "A"))
        self.play(game, future)
        self.assertEqual((4, 4), self.stats(game, land))
        self.cast_for(game, "A", donate, ["B", land.ref])
        self.finish(game)
        self.assertEqual((original, "B"), (self.current(game, land).logical_object_id, self.current(game, land).controller))
        self.assertEqual((2, 2), self.stats(game, land))
        self.replay(game, load=True)

    def test_native_ability_loss_removes_only_grants_and_restores_live_timestamped_stats(self):
        game = self.session(158003)
        source = self.add(game.engine, "Druid Class")
        land = self.add(game.engine, "Forest")
        self.add(game.engine, "Plains")
        self.add(game.engine, "Island")
        self.add(game.engine, "Humility", seat="B")
        suppression = self.add(game.engine, "Dress Down", seat="B", zone="hand")
        removal = self.add(game.engine, "Naturalize", zone="hand")
        self.assert_closed(game, source)
        self.prepare_levels(game)
        self.level_up(game, source, 2)
        self.finish(game)
        self.choose_animation(game, source, land)
        self.finish(game)
        self.assertEqual((3, 3), self.stats(game, land))
        (granted,), absent = self.fragments(game, land), self.fragments(game, source)
        self.assertNotIn(granted, absent)
        self.assertIn("haste", game.engine._combat_keywords(self.current(game, land)))
        self.cast_for(game, "B", suppression)
        self.finish(game)
        self.assertTrue({"land", "creature"} <= set(game.engine._effective_type_parts(self.current(game, land))[0]))
        self.assertEqual((1, 1), self.stats(game, land))
        self.assertNotIn(granted, self.fragments(game, land))
        self.assertNotIn("haste", game.engine._combat_keywords(self.current(game, land)))
        game = self.replay(game, load=True)
        self.cast_for(game, "A", removal, [suppression.ref])
        self.finish(game)
        self.assertEqual((3, 3), self.stats(game, land))
        self.assertIn(granted, self.fragments(game, land))
        self.replay(game, load=True)

    def test_native_blink_before_and_after_resolution_uses_original_target_only(self):
        for before in (True, False):
            with self.subTest(before=before):
                game = self.session(158004 + before)
                source = self.add(game.engine, "Druid Class")
                land = self.add(game.engine, "Forest")
                other = self.add(game.engine, "Plains")
                flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
                self.assert_closed(game, source)
                self.prepare_levels(game, U=1)
                self.level_up(game, source, 2)
                self.finish(game)
                self.choose_animation(game, source, land)
                if not before:
                    self.finish(game)
                    self.assertEqual((2, 2), self.stats(game, land))
                old = self.current(game, land).logical_object_id
                self.cast_for(game, "A", flicker, [land.ref, other.ref])
                self.finish(game)
                self.assertNotEqual(old, self.current(game, land).logical_object_id)
                self.assertEqual({"land"}, set(game.engine._effective_type_parts(self.current(game, land))[0]))
                self.assertFalse(self.fragments(game, land))
                self.assertNotIn("haste", game.engine._combat_keywords(self.current(game, land)))
                self.replay(game, load=True)

    def test_binding_requires_a_controlled_target_and_granted_only_child(self):
        game = self.session(158006)
        source = self.add(game.engine, "Druid Class")
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        parent, = [program for program in programs if program.provenance.get("template_id") == PARENT_TEMPLATE]
        child, = [program for program in programs if program.provenance.get("template_id") == GRANT_TEMPLATE]
        self.assertTrue(granted_land_program_dependencies(parent))
        self.assertTrue(granted_land_program_dependencies(child))
        self.assertEqual(child.key, parent.effects[0]["characteristics"]["grant_key"])
        for altered in (replace(parent, target_schema={**dict(parent.target_schema), "controller_relation": "any"}),
                        replace(child, provenance={key: value for key, value in child.provenance.items()
                                                   if key != "granted_only"})):
            with self.subTest(altered=altered.ability_id), self.assertRaises(ValueError):
                granted_land_program_dependencies(altered)
