"""One announced creature receives temporary control and a separate goad duration."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
import test_next_player_untap_restrictions as native_turns
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


BESMIRCH = "Besmirch"


class TargetedControlUntapGoadTests(InheritedNativeFixture, unittest.TestCase):
    playing = native_turns.NextPlayerUntapRestrictionTests.playing

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "targeted-control-untap-goad.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/targeted-control-untap-goad-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Targeted control and goad", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def current(self, game, card):
        return game.state.cards[card.object_id]

    def haste(self, game, card):
        data = game.engine._effective_card_data(self.current(game, card))
        return "haste" in {keyword.casefold() for keyword in data["keywords"]}

    def attackers(self, game, seat):
        self.until(game, lambda item: item.state.active_player == seat and item.state.pending_decision is not None
                   and item.state.pending_decision.kind == "combat.attackers")

    def submit_attack(self, game, seat, attackers, *, accepted=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, {"action_id": "attack", "attackers": attackers})
        self.assertEqual(accepted, result.ok, result.summary)
        if not accepted:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_actual_acquired_haste_attacks_and_goad_survives_cleanup_and_return(self):
        game = self.playing(61127291)
        spell = self.add(game.engine, BESMIRCH, zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", seat="B")
        self.assert_closed(game, spell)
        creature.tapped = True
        origin = (creature.logical_object_id, creature.zone_timestamp)
        self.prepare(game, actor="A", active="A", mana={"C": 1, "R": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", spell, [creature.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        current = self.current(game, creature)
        self.assertEqual(("A", "B", False), (current.controller, current.owner, current.tapped))
        self.assertTrue(self.haste(game, creature))
        self.assertEqual(origin, (current.logical_object_id, current.zone_timestamp))

        self.attackers(game, "A")
        self.submit_attack(game, "A", {}, accepted=False)
        self.submit_attack(game, "A", {creature.ref: "C"})
        turn = game.state.turn_sequence
        self.until(game, lambda item: item.state.turn_sequence > turn)
        self.assertEqual("B", self.current(game, creature).controller)
        self.assertFalse(self.haste(game, creature))
        self.assertFalse(self.current(game, creature).tapped)

        self.attackers(game, "B")
        self.submit_attack(game, "B", {}, accepted=False)
        self.submit_attack(game, "B", {creature.ref: "A"}, accepted=False)
        self.submit_attack(game, "B", {creature.ref: "C"})
        self.replay(game, load=True)

    def test_actual_departure_of_the_only_target_prevents_every_result(self):
        game = self.playing(61127292)
        spell = self.add(game.engine, BESMIRCH, zone="hand")
        creature = self.add(game.engine, "Grizzly Bears", seat="B")
        reply = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        for card in (spell, creature, reply):
            self.assert_closed(game, card)
        creature.tapped = True
        self.prepare(game, actor="A", active="A", mana={"C": 1, "R": 2})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast_for(game, "A", spell, [creature.ref])
        self.cast_for(game, "B", reply, [creature.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", self.current(game, creature).zone)
        self.assertEqual("B", self.current(game, creature).controller)
        self.assertFalse(self.haste(game, creature))
        self.assertEqual("graveyard", self.current(game, spell).zone)
        self.replay(game, load=True)

    def test_full_original_requires_same_target_and_all_printed_results(self):
        original = self.db.lookup(BESMIRCH, fuzzy=False)
        report, semantics = register_card(self.db, self.registry, "Besmirch")
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        spell, = semantics.programs_for_oracle(original.oracle_id)
        self.assertEqual(("gain_control", "grant_keyword_until_end_of_turn", "untap", "goad"),
                         tuple(effect["op"] for effect in spell.effects))
        self.assertEqual({"$target.0"}, {effect["card"] for effect in spell.effects})
        self.assertNotIn("controller_relation", spell.target_schema)
        for old, new in (("target creature", "target permanent"), ("Untap and goad", "Untap and tap"),
                         ("Until end of turn", "Until your next turn")):
            with self.subTest(new=new):
                modified = replace(original, oracle_text=original.oracle_text.replace(old, new))
                self.assertNotEqual("exact", compile_oracle_card(
                    modified, capability_registry=self.registry, capability_profile="commander_review",
                ).status)


class AnnouncedEntryControlBindingTests(unittest.TestCase):
    def test_source_entry_control_requires_owned_trigger_and_per_opponent_plan(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules.targeted_control_set import (
            TARGETED_CONTROL_SET_CAPABILITY, TARGETED_CONTROL_SET_MECHANICS,
            targeted_control_set_effect, targeted_control_set_runtime_dependencies,
            targeted_control_set_schema,
        )

        program = {
            "ability_id": "trigger:front:archive", "event": "permanent.enter.self",
            "active_zone": "battlefield", "event_condition": None, "cost_schema": None,
            "handlers": (), "trigger_limit": None, "effects": (targeted_control_set_effect(),),
            "target_schema": targeted_control_set_schema(per_opponent=True),
            "coverage": (*TARGETED_CONTROL_SET_MECHANICS, CURRENT_ABILITY_FRAGMENT_COVERAGE,
                         "triggered_ability", "trigger-event-normalized-zone-change", "fixed-per-player-target-set"),
        }
        required = targeted_control_set_runtime_dependencies(SimpleNamespace(**program))
        self.assertLessEqual({TARGETED_CONTROL_SET_CAPABILITY, "target.set.one_per_player",
                              "target.revalidate_resolution", "trigger.event.normalized_zone_change",
                              "trigger.placement.apnap"}, set(required))
        ordinary = {**program, "active_zone": "stack", "event": "resolve", "ability_id": "spell:front"}
        self.assertIn(TARGETED_CONTROL_SET_CAPABILITY,
                      targeted_control_set_runtime_dependencies(SimpleNamespace(**ordinary)))
        for changed in (
            {"event": "permanent.enter"}, {"event": "creature.attacks"}, {"ability_id": "spell:front"},
            {"cost_schema": {}}, {"trigger_limit": {}}, {"event_condition": {}}, {"handlers": ({},)},
            {"coverage": TARGETED_CONTROL_SET_MECHANICS}, {"target_schema": targeted_control_set_schema()},
            {"target_schema": {**program["target_schema"], "retain_controller": False}},
            {"effects": ({**program["effects"][0], "controller": "$target.0"},)},
            {"effects": (*program["effects"], {"op": "draw", "count": 1})},
        ):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                targeted_control_set_runtime_dependencies(SimpleNamespace(**{**program, **changed}))


class SyntheticAnnouncedEntryControlNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "synthetic-entry-control.sqlite3"
        fixture = path.with_suffix(".json")
        records = [
            {"oracle_id": "00000000-0000-4000-8000-000000794221", "name": "Archive Relay Prototype",
             "mana_cost": "{1}", "cmc": 1, "type_line": "Artifact", "oracle_text": "When this artifact enters, perform an archive relay.",
             "colors": [], "color_identity": []},
            {"oracle_id": "00000000-0000-4000-8000-000000794222", "name": "Archive Relay Interruption",
             "mana_cost": "{U}", "cmc": 1, "type_line": "Instant",
             "oracle_text": "Return target creature to its owner's hand. You gain 1 life.",
             "colors": ["U"], "color_identity": ["U"]},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [
            {**record, "layout": "normal", "legalities": {"commander": "legal"}} for record in records
        ]}), encoding="utf-8")
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Synthetic source entry", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_entry_transfer_uses_still_legal_refs_and_preserves_ownership_through_replay(self):
        from quorune.compiler import effect_template_composition as templates
        from quorune.rules.targeted_control_set import (
            TARGETED_CONTROL_SET_MECHANICS, targeted_control_set_effect, targeted_control_set_schema,
        )

        original = templates._whole_contextual_effect_template

        def compile_synthetic_body(text, **kwargs):
            if text.strip().casefold().rstrip(".") == "perform an archive relay":
                return ("fixture-archive-relay", (targeted_control_set_effect(),),
                        targeted_control_set_schema(per_opponent=True),
                        (*TARGETED_CONTROL_SET_MECHANICS, "fixed-per-player-target-set"))
            return original(text, **kwargs)

        with patch.object(templates, "_whole_contextual_effect_template", side_effect=compile_synthetic_body):
            game = self.session(794221)
            engine = game.engine
            source = self.add(engine, "Archive Relay Prototype", zone="hand")
            response = self.add(engine, "Archive Relay Interruption", seat="B", zone="hand")
            retained = self.add(engine, "Generic Bound Body", seat="D", zone="hand", ref="archive-retained")
            engine.move_card(retained.object_id, "battlefield", controller="B", log=False)
            retained.tapped = True
            duplicate = self.add(engine, "Generic Bound Body", seat="B", ref="archive-duplicate-controller")
            departed = self.add(engine, "Generic Bound Body", seat="C", ref="archive-departed")
            self.assert_closed(game, source)
            self.assert_closed(game, response)
            self.prepare(game, mana={"W": 1})
            game.state.players["B"].mana_pool["U"] = 1
            self.checkpoint(game)
            self.cast_for(game, "A", source)
            self.assertEqual("semantic.target", self.resolve(game).kind)
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [retained.ref, duplicate.ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.target(game, "A", [retained.ref, departed.ref])
            self.cast_for(game, "B", response, [departed.ref])
            game = self.replay(game, load=True)
            self.assertIsNone(self.resolve(game))
            current = game.state.cards[retained.object_id]
            self.assertEqual(("A", "D", False), (current.controller, current.owner, current.tapped))
            self.assertIn("haste", {key.casefold() for key in game.engine._combat_keywords(current)})
            self.assertEqual("B", game.state.cards[duplicate.object_id].controller)
            self.assertEqual("hand", game.state.cards[departed.object_id].zone)
            self.replay(game, load=True)
