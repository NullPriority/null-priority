"""Native Temur Battle Rage targets, live Ferocious, and combat replay."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture, SelectedCatalogFixture
from native_database_fixture import native_database_setup
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.ferocious_keyword_append import FEROCIOUS_KEYWORD_CAPABILITY, ferocious_creature_condition
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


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


_BREAK_OF_DAY_CARD = {
    "oracle_id": "59674589-b174-4150-b8d6-30d25c5ead4c",
    "name": "Break of Day",
    "mana_cost": "{1}{W}",
    "cmc": 2.0,
    "type_line": "Instant",
    "oracle_text": (
        "Creatures you control get +1/+1 until end of turn.\n"
        "Fateful hour \u2014 If you have 5 or less life, those creatures gain indestructible until end of turn. "
        '(Damage and effects that say "destroy" don\'t destroy them.)'
    ),
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["W"],
    "color_identity": ["W"],
    "keywords": ["Fateful hour"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2012-02-03",
    "faces": [],
    "legalities": {
        "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
        "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
        "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
        "pauper": "legal", "paupercommander": "legal", "penny": "legal", "pioneer": "not_legal",
        "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
        "timeless": "not_legal", "tlr": "legal", "vintage": "legal",
    },
}

_EFFLORESCENCE_CARD = {
    "oracle_id": "181da74b-53fb-4e46-afc0-e7c990fda128",
    "name": "Efflorescence",
    "mana_cost": "{2}{G}",
    "cmc": 3.0,
    "type_line": "Instant",
    "oracle_text": (
        "Put two +1/+1 counters on target creature.\n"
        "Infusion \u2014 If you gained life this turn, that creature also gains trample and indestructible until end of turn."
    ),
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["G"],
    "color_identity": ["G"],
    "keywords": ["Infusion"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2026-04-24",
    "faces": [],
    "legalities": {
        "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
        "duel": "legal", "future": "legal", "gladiator": "legal", "historic": "legal",
        "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
        "pauper": "legal", "paupercommander": "legal", "penny": "legal", "pioneer": "legal",
        "predh": "not_legal", "premodern": "not_legal", "standard": "legal", "standardbrawl": "legal",
        "timeless": "legal", "tlr": "legal", "vintage": "legal",
    },
}


_VIOLENT_URGE_CARD = {
    "oracle_id": "0ef80a38-f464-4d1f-9e81-d4087d6ecc9b",
    "name": "Violent Urge",
    "mana_cost": "{R}",
    "cmc": 1.0,
    "type_line": "Instant",
    "oracle_text": (
        "Target creature gets +1/+0 and gains first strike until end of turn.\n"
        "Delirium \u2014 If there are four or more card types among cards in your graveyard, "
        "that creature gains double strike until end of turn."
    ),
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["R"],
    "color_identity": ["R"],
    "keywords": ["Delirium"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2024-09-27",
    "faces": [],
    "legalities": {
        "alchemy": "legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
        "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
        "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
        "pauper": "not_legal", "paupercommander": "not_legal", "penny": "not_legal", "pioneer": "legal",
        "predh": "not_legal", "premodern": "not_legal", "standard": "legal", "standardbrawl": "legal",
        "timeless": "legal", "tlr": "legal", "vintage": "legal",
    },
}

_STOLEN_VITALITY_CARD = {
    "oracle_id": "bd7454f3-57bc-44f4-bd58-54e883c699fd",
    "name": "Stolen Vitality",
    "mana_cost": "{1}{R}",
    "cmc": 2.0,
    "type_line": "Instant",
    "oracle_text": (
        "Target creature gets +3/+1 until end of turn. If it's your turn, that creature gains trample "
        "until end of turn. Otherwise, it gains first strike until end of turn. "
        "(A creature with trample can deal excess combat damage to the player or planeswalker it's attacking. "
        "A creature with first strike deals combat damage before creatures without first strike.)"
    ),
    "power": None,
    "toughness": None,
    "loyalty": None,
    "defense": None,
    "colors": ["R"],
    "color_identity": ["R"],
    "keywords": [],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2022-01-28",
    "faces": [],
    "legalities": {
        "alchemy": "not_legal", "brawl": "legal", "commander": "legal", "competitivebrawl": "legal",
        "duel": "legal", "future": "not_legal", "gladiator": "legal", "historic": "legal",
        "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
        "pauper": "legal", "paupercommander": "legal", "penny": "not_legal", "pioneer": "legal",
        "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
        "timeless": "legal", "tlr": "legal", "vintage": "legal",
    },
}


class SpellMasteryKeywordAppendTests(SelectedCatalogFixture, unittest.TestCase):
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
        extra.write_text(json.dumps({
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [
                _KYTHEONS_TACTICS_CARD, _BREAK_OF_DAY_CARD, _EFFLORESCENCE_CARD,
                _VIOLENT_URGE_CARD, _STOLEN_VITALITY_CARD,
            ],
            "rulings": [],
        }), encoding="utf-8")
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

    def test_break_of_day_and_efflorescence_compile_with_exact_conditions_and_reject_variants(self):
        from quorune.rules.ferocious_keyword_append import (
            FATEFUL_HOUR_KEYWORD_TEMPLATE, INFUSION_KEYWORD_TEMPLATE,
            fateful_hour_condition, infusion_life_gained_condition,
        )

        break_of_day = self.db.lookup("Break of Day")
        ir = compile_oracle_card(break_of_day, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(FATEFUL_HOUR_KEYWORD_TEMPLATE, node.template_id)
        self.assertEqual(fateful_hour_condition().to_dict(), node.effects[1]["condition"])
        self.assertEqual(["Indestructible"], node.effects[1]["effects"][0]["keywords"])
        self.assertTrue(compile_oracle_card(
            replace(break_of_day, oracle_text=break_of_day.oracle_text.replace("5 or less", "6 or less")),
            capability_registry=self.registry, capability_profile="commander_review",
        ).material_residuals)

        efflorescence = self.db.lookup("Efflorescence")
        ir = compile_oracle_card(efflorescence, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(INFUSION_KEYWORD_TEMPLATE, node.template_id)
        self.assertEqual(1, node.target_schema["count"])
        self.assertEqual(2, node.effects[0]["amount"])
        self.assertEqual(infusion_life_gained_condition().to_dict(), node.effects[1]["condition"])
        self.assertEqual(["Trample", "Indestructible"], [c["keyword"] for c in node.effects[1]["effects"]])
        self.assertTrue(compile_oracle_card(
            replace(efflorescence, oracle_text=efflorescence.oracle_text.replace("two +1/+1", "three +1/+1")),
            capability_registry=self.registry, capability_profile="commander_review",
        ).material_residuals)

    def test_break_of_day_pumps_and_grants_indestructible_only_at_five_or_less_life(self):
        for life in (6, 5):
            with self.subTest(life=life):
                game = self.session(7021960 + life)
                spell = self.add(game.engine, "Break of Day", zone="hand")
                own = self.add(game.engine, "Grizzly Bears", ref="fateful-own-bear")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="fateful-foreign-bear")
                game.state.players["A"].life = life
                self.assert_closed(game, spell)
                scenario.prepare_checkpoint(self, game, mana={"C": 1, "W": 1})
                self.cast_for(game, "A", spell)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((3, 3), self.stats(game, own))
                self.assertEqual((2, 2), self.stats(game, foreign))
                expected = {"indestructible"} if life <= 5 else set()
                self.assertEqual(expected, self.keywords(game, own))
                self.assertFalse(self.keywords(game, foreign))
                game = self.replay(game, load=True)
                self.until(game, lambda match: match.state.active_player == "B")
                self.assertEqual((2, 2), self.stats(game, own))
                self.assertFalse(self.keywords(game, own))
                self.replay(game, load=True)

    def test_efflorescence_places_counters_and_grants_keywords_only_if_life_gained_this_turn(self):
        for gained_life in (0, 2):
            with self.subTest(gained_life=gained_life):
                game = self.session(7021970 + gained_life)
                spell = self.add(game.engine, "Efflorescence", zone="hand")
                target = self.add(game.engine, "Grizzly Bears", ref="infusion-target")
                if gained_life:
                    game.engine._record_turn_history(
                        "player_gained_life",
                        target="A",
                        target_kind="player",
                        amount=gained_life,
                    )
                self.assert_closed(game, spell)
                scenario.prepare_checkpoint(self, game, mana={"C": 2, "G": 1})
                self.cast_for(game, "A", spell, (target.ref,))
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, game.state.cards[target.object_id].counters.get("+1/+1", 0))
                self.assertEqual((4, 4), self.stats(game, target))
                expected = {"trample", "indestructible"} if gained_life > 0 else set()
                self.assertEqual(expected, self.keywords(game, target))
                game = self.replay(game, load=True)
                self.until(game, lambda match: match.state.active_player == "B")
                self.assertEqual((4, 4), self.stats(game, target))
                self.assertFalse(self.keywords(game, target))
                self.replay(game, load=True)

    def _turn_spell_catalog(self):
        import os
        from scripts.build_test_database import _card_payload

        if os.environ.get("QUORUNE_PINNED_CARD_DB"):
            self.use_selected_catalog()
        for expected in (_STOLEN_VITALITY_CARD, _VIOLENT_URGE_CARD):
            record = self.db.by_oracle_id(expected["oracle_id"])
            self.assertEqual(expected, {**_card_payload(record), "faces": list(record.faces)})
            self.assertEqual([], self.db.rulings(record))

    def test_violent_urge_and_stolen_vitality_compile_with_exact_conditions_and_reject_variants(self):
        from quorune.rules.ferocious_keyword_append import (
            DELIRIUM_KEYWORD_TEMPLATE, TURN_CHOICE_KEYWORD_TEMPLATE,
            controller_turn_condition, delirium_condition,
        )

        self._turn_spell_catalog()
        violent_urge = self.db.lookup("Violent Urge")
        ir = compile_oracle_card(violent_urge, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(DELIRIUM_KEYWORD_TEMPLATE, node.template_id)
        self.assertEqual(1, node.target_schema["count"])
        self.assertEqual(delirium_condition().to_dict(), node.effects[2]["condition"])
        self.assertEqual(["Double Strike"], [c["keyword"] for c in node.effects[2]["effects"]])
        self.assertTrue(compile_oracle_card(
            replace(violent_urge, oracle_text=violent_urge.oracle_text.replace("four or more", "five or more")),
            capability_registry=self.registry, capability_profile="commander_review",
        ).material_residuals)

        stolen = self.db.lookup("Stolen Vitality")
        ir = compile_oracle_card(stolen, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual((), ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(TURN_CHOICE_KEYWORD_TEMPLATE, node.template_id)
        self.assertEqual((0, len(stolen.oracle_text)), (node.span.start, node.span.end))
        self.assertEqual(["creature"], node.target_schema["types_any"])
        self.assertEqual(1, node.target_schema["count"])
        self.assertEqual((3, 1), (node.effects[0]["power"], node.effects[0]["toughness"]))
        self.assertEqual(controller_turn_condition().to_dict(), node.effects[1]["condition"])
        self.assertEqual(["Trample"], [c["keyword"] for c in node.effects[1]["effects"]])
        self.assertEqual(["First Strike"], [c["keyword"] for c in node.effects[1]["otherwise_effects"]])
        pump, conditional = node.effects
        for result in (pump, *conditional["effects"], *conditional["otherwise_effects"]):
            self.assertEqual("$target.0", result["card"])
        self.assertTrue({"target.revalidate_resolution", "resolution.effect.public_condition",
                         "combat.damage.assignment.trample", "combat.damage.participation.strike_steps",
                         "continuous.resolution.fixed_characteristics_until_end_of_turn"}
                        <= set(node.capability_dependencies))
        self.assertTrue(compile_oracle_card(
            replace(stolen, oracle_text=stolen.oracle_text.replace("+3/+1", "+2/+1")),
            capability_registry=self.registry, capability_profile="commander_review",
        ).material_residuals)

    def test_violent_urge_grants_double_strike_only_with_delirium(self):
        gy_cards = ("Unsummon", "Kytheon's Tactics", "Grizzly Bears", "Generic Bound Plains")
        for count in (3, 4):
            with self.subTest(gy_type_count=count):
                game = self.session(7021980 + count)
                spell = self.add(game.engine, "Violent Urge", zone="hand")
                target = self.add(game.engine, "Grizzly Bears", ref="delirium-target")
                for idx, name in enumerate(gy_cards[:count]):
                    self.add(game.engine, name, zone="graveyard", ref=f"delirium-gy-{idx}")
                self.assert_closed(game, spell)
                scenario.prepare_checkpoint(self, game, mana={"R": 1})
                self.cast_for(game, "A", spell, (target.ref,))
                self.assertIsNone(self.resolve(game))
                self.assertEqual((3, 2), self.stats(game, target))
                expected = {"first strike", "double strike"} if count >= 4 else {"first strike"}
                self.assertEqual(expected, self.keywords(game, target))
                game = self.replay(game, load=True)
                self.until(game, lambda match: match.state.active_player == "B")
                self.assertEqual((2, 2), self.stats(game, target))
                self.assertFalse(self.keywords(game, target))
                self.replay(game, load=True)

    def test_turn_choice_requires_its_branches_independently_of_ferocious(self):
        from capability_registry_support import assert_program_authority
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.rules.ferocious_keyword_append import TURN_CHOICE_KEYWORD_CAPABILITY
        from test_controller_creature_keyword_absence import register_card

        self._turn_spell_catalog()
        card = self.db.lookup("Stolen Vitality")
        report, semantics = register_card(self.db, self.registry, card.name)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = (p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "resolve")
        assert_program_authority(
            self, self.registry, card, program, TURN_CHOICE_KEYWORD_CAPABILITY,
            independent=(FEROCIOUS_KEYWORD_CAPABILITY, "condition.creature.fixed_numeric_exists"),
        )
        pump, wrapper = program.effects
        opposite = dict(wrapper, effects=wrapper["otherwise_effects"], otherwise_effects=wrapper["effects"])
        for altered in (opposite, dict(wrapper, otherwise_effects=[])):
            changed = replace(program, effects=(pump, altered))
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
            self.assertTrue(result["blockers"])

    def test_stolen_vitality_branches_on_controller_turn(self):
        from quorune.rules.ferocious_keyword_append import TURN_CHOICE_KEYWORD_TEMPLATE

        self._turn_spell_catalog()
        for seed, active, recipient in ((7021991, "A", "A"), (7021990, "B", "A"), (7021992, "A", "B")):
            with self.subTest(active=active, recipient=recipient):
                game = self.session(seed)
                spell = self.add(game.engine, "Stolen Vitality", zone="hand")
                target = self.add(game.engine, "Grizzly Bears", seat=recipient, ref="vitality-target")
                lands = [self.add(game.engine, name) for name in ("Mountain", "Plains")]
                scenario.prepare_checkpoint(self, game, spell, actor=active, active=active)
                self.cast_for(game, "A", spell, (target.ref,))
                self.assertTrue(all(game.state.cards[land.object_id].tapped for land in lands))
                program = game.engine.semantics.get(game.state.stack[-1].semantic_key)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
                self.assertEqual(TURN_CHOICE_KEYWORD_TEMPLATE, program.provenance["template_id"])
                self.assertEqual((2, 2), self.stats(game, target))
                self.assertFalse(self.keywords(game, target))
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual((5, 3), self.stats(game, target))
                expected = {"trample"} if active == "A" else {"first strike"}
                self.assertEqual(expected, self.keywords(game, target))
                game = self.replay(game, load=True)
                self.assertEqual((5, 3), self.stats(game, target))
                self.assertEqual(expected, self.keywords(game, target))
                turn = game.state.turn_sequence
                self.until(game, lambda match: match.state.turn_sequence > turn)
                self.assertEqual((2, 2), self.stats(game, target))
                self.assertFalse(self.keywords(game, target))
                self.replay(game, load=True)

    def test_stolen_vitality_rejects_illegal_targets_and_loses_both_results_on_departure(self):
        self._turn_spell_catalog()
        for index, active in enumerate(("A", "B")):
            with self.subTest(active=active):
                game = self.session(7021993 + index)
                spell = self.add(game.engine, "Stolen Vitality", zone="hand")
                target = self.add(game.engine, "Grizzly Bears", seat="B", ref="departing-target")
                other = self.add(game.engine, "Grizzly Bears", ref="other-creature")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="private-bounce")
                island = self.add(game.engine, "Island", seat="B")
                lands = [self.add(game.engine, name) for name in ("Mountain", "Plains")]
                scenario.prepare_checkpoint(self, game, spell, bounce, actor=active, active=active)
                self.priority(game, "A")
                offer = self.action(game, "A", spell)
                self.assertEqual({target.ref, other.ref}, set(offer["target_schema"]["legal_refs"]))
                self.assertNotIn(bounce.ref, str(game.packet("pilot:A", full=True)))
                for seat, refs in (("C", [target.ref]), ("A", []), ("A", [island.ref]),
                                   ("A", ["B"]), ("A", [target.ref, other.ref])):
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, {
                        "action_id": offer["id"], "targets": refs, "pay": "auto",
                    })
                self.assertFalse(any(game.state.cards[land.object_id].tapped for land in lands))
                self.cast_for(game, "A", spell, (target.ref,))
                original = game.state.stack[-1].ref
                self.cast_for(game, "B", bounce, (target.ref,))
                self.assertTrue(all(game.state.cards[land.object_id].tapped for land in (*lands, island)))
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[target.object_id].zone)
                self.assertEqual("stack", game.state.cards[spell.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                events = [event for event in game.state.events if event.details.get("stack") == original]
                self.assertEqual(["all targets illegal on resolution"],
                                 [event.details["reason"] for event in events if event.code == "stack.counter"])
                self.assertFalse(any(event.code == "stack.resolve" for event in events))
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertEqual("hand", game.state.cards[target.object_id].zone)
                self.assertFalse(self.keywords(game, target))
                self.assertEqual((2, 2), self.stats(game, other))
                self.assertFalse(self.keywords(game, other))
                restored = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))
