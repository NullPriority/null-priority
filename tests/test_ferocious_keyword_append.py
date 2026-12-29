"""Native Temur Battle Rage targets, live Ferocious, and combat replay."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.ferocious_keyword_append import FEROCIOUS_KEYWORD_CAPABILITY, ferocious_creature_condition


NAME = "Temur Battle Rage"


class FerociousKeywordAppendTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="ferocious-keyword.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "equipped-color-upkeep-counter-cards.json",
            "resolution-mana-choice-cards.json",
            "ferocious-keyword-append-cards.json",
        ),
        deck_name="Native Ferocious",
        land="Generic Bound Plains",
    )

    def setup(self, seed, *, target_seat="A"):
        game = self.session(seed)
        spell = self.add(game.engine, NAME, zone="hand")
        target = self.add(game.engine, "Grizzly Bears", seat=target_seat, ref="ferocious-target")
        target.acquired_control_turn_count = -1
        qualifier = self.add(game.engine, "Grizzly Bears", ref="ferocious-power-source")
        qualifier.counters["+1/+1"] = 2
        removal = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        return game, spell, target, qualifier, removal

    def keywords(self, game, card):
        return set(game.engine._combat_keywords(game.state.cards[card.object_id]))

    def test_temur_strict_source_and_same_target_bound_shape(self):
        record = self.db.lookup(NAME)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        spell, = ir.faces[0].nodes
        self.assertIn(FEROCIOUS_KEYWORD_CAPABILITY, spell.capability_dependencies)
        self.assertEqual(1, spell.target_schema["count"])
        prefix, wrapper = spell.effects
        self.assertEqual(("Double Strike", "$target.0"), (prefix["keyword"], prefix["card"]))
        self.assertEqual(ferocious_creature_condition().to_dict(), wrapper["condition"])
        child, = wrapper["effects"]
        self.assertEqual(("Trample", "$target.0"), (child["keyword"], child["card"]))
        for before, after in (("power 4", "power 3"), ("That creature also", "Another target creature also")):
            variant = replace(record, oracle_text=record.oracle_text.replace(before, after))
            residual = compile_oracle_card(variant, capability_registry=self.registry, capability_profile="commander_review")
            self.assertTrue(residual.material_residuals, after)
        from quorune.compiler import ferocious_keyword_append as lowering

        with patch.object(lowering, "ferocious_keyword_append_template", return_value=None):
            omitted = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
            self.assertTrue(omitted.material_residuals)
        game = self.session(7021900)
        self.assert_closed(game, self.add(game.engine, NAME, zone="hand"))

    def test_temur_ordinary_double_strike_when_ferocious_is_lost(self):
        game, spell, target, qualifier, removal = self.setup(7021901, target_seat="B")
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "R": 1})
        self.cast_for(game, "A", spell, (target.ref,))
        self.cast_for(game, "B", removal, (qualifier.ref,))
        pending = self.replay(game, load=True)
        self.assertIsNone(self.resolve(pending))
        self.assertEqual("hand", pending.state.cards[qualifier.object_id].zone)
        self.assertEqual({"double strike"}, self.keywords(pending, target))
        self.replay(pending, load=True)

    def test_temur_trample_uses_both_damage_steps_and_expires_at_cleanup(self):
        game, spell, target, qualifier, removal = self.setup(7021902)
        blocker = self.add(game.engine, "Grizzly Bears", seat="B", ref="ferocious-blocker")
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "R": 1})
        self.cast_for(game, "A", spell, (target.ref,))
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"double strike", "trample"}, self.keywords(game, target))
        self.cast_for(game, "B", removal, (qualifier.ref,))
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"double strike", "trample"}, self.keywords(game, target))
        self.attack(game, [(target, "B")])
        self.until(game, lambda match: match.state.pending_decision.kind == "combat.blockers")
        life = game.state.players["B"].life
        result = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: target.ref}})
        self.assertTrue(result.ok, result.summary)
        self.until(game, lambda match: match.state.pending_decision.kind == "combat.damage")
        game = self.replay(game, load=True)
        first = scenario.accepted_action(self, game.act, "pilot:A", {"a": "dmg", "assignments": [
            {"source": target.ref, "target": blocker.ref, "amount": 2},
        ]})
        self.assertEqual(life, game.state.players["B"].life)
        self.assertEqual("graveyard", game.state.cards[blocker.object_id].zone)
        self.until(game, lambda match: (
            match.state.players["B"].life < life or match.state.pending_decision.kind == "combat.damage"
        ))
        if game.state.players["B"].life == life:
            regular = scenario.accepted_action(self, game.act, "pilot:A", {"a": "dmg", "assignments": [
                {"source": target.ref, "target": "B", "amount": 2},
            ]})
        self.assertEqual(life - 2, game.state.players["B"].life)
        self.until(game, lambda match: (
            match.state.active_player == "B" or match.state.pending_decision.kind == "cleanup.discard"
        ))
        if game.state.active_player == "A":
            cleanup = scenario.accepted_action(self, game.act, "pilot:A", {"a": "discard", "cards": [qualifier.ref]})
        self.until(game, lambda match: match.state.active_player == "B")
        self.assertFalse(self.keywords(game, target))
        self.replay(game, load=True)

    def test_temur_illegal_only_target_fizzles_both_grants(self):
        game, spell, target, _, removal = self.setup(7021903)
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "R": 1})
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row["id"] for row in actions if row["id"].startswith(f"cast:{spell.ref}")]
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", {"action_id": action, "targets": [target.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", spell, (target.ref,))
        self.cast_for(game, "B", removal, (target.ref,))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[target.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertFalse(self.keywords(game, target))
        self.replay(game, load=True)


_KYTHEONS_TACTICS_CARD = {
    "oracle_id": "8ecbbf14-68c3-4378-9fce-383f9d901bfa",
    "name": "Kytheon's Tactics",
    "mana_cost": "{1}{W}{W}",
    "cmc": 3.0,
    "type_line": "Sorcery",
    "oracle_text": (
        "Creatures you control get +2/+1 until end of turn.\n"
        "Spell mastery \u2014 If there are two or more instant and/or sorcery cards in your graveyard, "
        "those creatures also gain vigilance until end of turn. (Attacking doesn't cause them to tap.)"
    ),
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["W"],
    "color_identity": ["W"],
    "keywords": ["Spell mastery"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2015-07-17",
    "faces": [],
    "legalities": {
        "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
        "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
        "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
        "pauper": "legal", "paupercommander": "legal", "penny": "not_legal", "pioneer": "legal",
        "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
        "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
    },
}


class SpellMasteryKeywordAppendTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        extra = Path(cls.temporary.name) / "spell-mastery-keyword-append-cards.json"
        extra.write_text(json.dumps({"schema_version": 1, "cards": [_KYTHEONS_TACTICS_CARD]}), encoding="utf-8")
        path = Path(cls.temporary.name) / "spell-mastery-keyword.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/equipped-color-upkeep-counter-cards.json",
            ROOT / "tests/fixtures/resolution-mana-choice-cards.json",
            ROOT / "tests/fixtures/ferocious-keyword-append-cards.json",
            extra,
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Native Spell Mastery", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def keywords(self, game, card):
        return set(game.engine._combat_keywords(game.state.cards[card.object_id]))

    def test_kytheons_tactics_compiles_with_exact_spell_mastery_append_and_rejects_variants(self):
        from quorune.rules.ferocious_keyword_append import (
            SPELL_MASTERY_KEYWORD_TEMPLATE, spell_mastery_condition,
        )

        record = self.db.lookup("Kytheon's Tactics")
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        spell, = ir.faces[0].nodes
        self.assertEqual(SPELL_MASTERY_KEYWORD_TEMPLATE, spell.template_id)
        self.assertIn(FEROCIOUS_KEYWORD_CAPABILITY, spell.capability_dependencies)
        self.assertIsNone(spell.target_schema)
        prefix, wrapper = spell.effects
        self.assertEqual((2, 1), (prefix["power"], prefix["toughness"]))
        self.assertEqual(spell_mastery_condition().to_dict(), wrapper["condition"])
        child, = wrapper["effects"]
        self.assertEqual(["Vigilance"], child["keywords"])
        for before, after in (
            ("two or more", "three or more"),
            ("vigilance", "flying"),
            ("those creatures also", "another target creature also"),
        ):
            variant = replace(record, oracle_text=record.oracle_text.replace(before, after))
            residual = compile_oracle_card(variant, capability_registry=self.registry, capability_profile="commander_review")
            self.assertTrue(residual.material_residuals, after)

    def test_kytheons_tactics_pumps_without_spell_mastery_and_grants_vigilance_with_two_spells(self):
        for spell_count in (1, 2):
            with self.subTest(spell_count=spell_count):
                game = self.session(7021950 + spell_count)
                spell = self.add(game.engine, "Kytheon's Tactics", zone="hand")
                own = self.add(game.engine, "Grizzly Bears", ref="mastery-own-bear")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="mastery-foreign-bear")
                for idx in range(spell_count):
                    self.add(game.engine, "Unsummon", zone="graveyard", ref=f"mastery-gy-{idx}")
                self.assert_closed(game, spell)
                scenario.prepare_checkpoint(self, game, mana={"C": 1, "W": 2})
                before_hash = authoritative_state_hash(game.state)
                self.cast_for(game, "A", spell)
                self.assertNotEqual(before_hash, authoritative_state_hash(game.state))
                self.assertIsNone(self.resolve(game))
                self.assertEqual((4, 3), self.stats(game, own))
                self.assertEqual((2, 2), self.stats(game, foreign))
                expected_keywords = {"vigilance"} if spell_count >= 2 else set()
                self.assertEqual(expected_keywords, self.keywords(game, own))
                self.assertFalse(self.keywords(game, foreign))
                game = self.replay(game, load=True)
                self.until(game, lambda match: match.state.active_player == "B")
                self.assertEqual((2, 2), self.stats(game, own))
                self.assertFalse(self.keywords(game, own))
                self.replay(game, load=True)
