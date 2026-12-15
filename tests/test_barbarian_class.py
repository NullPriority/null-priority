"""Barbarian Class uses real retained dice and ordinary Class level ownership."""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.retained_die_roll import CLASS_DICE_TARGET_TEMPLATE, RETAINED_EVENT
from scripts.build_test_database import build_fixture_database


BARBARIAN = "Barbarian Class"
COMMANDER = "Isamaru, Hound of Konda"


class BarbarianClassTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Grizzly Bears"},
            "source-attack-alone-cards.json": {COMMANDER},
            "hoarding-ogre-cards.json": {"Hoarding Ogre"},
        }
        files = [ROOT / "tests/fixtures/barbarian-class-cards.json"]
        for basename, names in support.items():
            data = json.loads((ROOT / "tests/fixtures" / basename).read_bytes())
            cards = [row for row in data["cards"] if row.get("name") in names]
            assert names == {row["name"] for row in cards}
            ids = {row["oracle_id"] for row in cards}
            data["cards"] = cards
            data["rulings"] = [row for row in data.get("rulings", ()) if row["oracle_id"] in ids]
            path = folder / basename
            path.write_text(json.dumps(data), encoding="utf-8")
            files.append(path)
        db = folder / "barbarian-class.sqlite3"
        build_fixture_database(files, db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(BARBARIAN, [
            DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [COMMANDER])

    def _gain_level(self, game, original, level):
        current = game.state.cards[original.object_id]
        self.priority(game, "A")
        ability, = (row for row in game.engine._activated_abilities(current)
                    if row.effect_text == f"Level {level}")
        action_id = f"activate:{current.ref}:{ability.ability_id}"
        result = game.act("pilot:A", {"action_id": action_id, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        self.assertEqual(level, game.state.cards[original.object_id].class_level)

    def test_barbarian_levels_grant_haste_and_targeted_menace_after_one_retained_roll(self):
        game = self.session(4353451)
        source = self.add(game.engine, BARBARIAN, zone="hand", ref="barbarian-class-source")
        roller = self.add(game.engine, "Hoarding Ogre", ref="barbarian-class-roller")
        recipient = self.add(game.engine, "Grizzly Bears", ref="barbarian-class-buff-target")
        foreign = self.add(game.engine, "Grizzly Bears", seat="C", ref="barbarian-class-foreign-creature")
        self.assert_closed(game, source)
        self.assert_closed(game, roller)
        self.prepare(game, mana={"C": 3, "R": 3})
        self.checkpoint(game)
        self.cast_for(game, "A", source, reserve={"C": 3, "R": 2})
        self.settle(game)
        self.assertNotIn("haste", game.engine._combat_keywords(game.state.cards[roller.object_id]))
        self._gain_level(game, source, 2)
        self.assertNotIn("haste", game.engine._combat_keywords(game.state.cards[roller.object_id]))
        self._gain_level(game, source, 3)
        self.assertIn("haste", game.engine._combat_keywords(game.state.cards[roller.object_id]))
        self.assertNotIn("haste", game.engine._combat_keywords(game.state.cards[foreign.object_id]))

        self.attack(game, [(roller, "B")])
        decision = self.resolve(game)
        if decision.kind == "semantic.choice":
            options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
            retained = next(option["id"] for option in options if option["id"].startswith("die:"))
            result = game.act("pilot:A", {"action_id": "choose", "choice": retained})
            self.assertTrue(result.ok, result.summary)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        game = self.replay(game, load=True)
        self.target(game, "A", [recipient.ref])
        self.settle(game)
        card = game.state.cards[recipient.object_id]
        self.assertEqual((4, 2), tuple(game.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness")))
        self.assertIn("menace", game.engine._combat_keywords(card))
        roll, = (event for event in game.state.events if event.code == "die.roll")
        self.assertEqual(("A", 20), (roll.actor, roll.details["sides"]))
        game = self.replay(game, load=True)
        self.assertEqual(3, game.state.cards[source.object_id].class_level)

    def test_barbarian_level_two_and_three_exact_typed_children_require_their_matchers(self):
        import _quorune_rules_native as native

        card = self.db.lookup(BARBARIAN, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.template_id == CLASS_DICE_TARGET_TEMPLATE)
        self.assertEqual(RETAINED_EVENT, trigger.event)
        self.assertEqual(("modify_stats_until_end_of_turn", "grant_keyword_until_end_of_turn"),
                         tuple(effect["op"] for effect in trigger.effects))
        for symbol in ("native_class_dice_target_menace_text", "native_class_controller_haste_text"):
            with patch.object(native, symbol, return_value=False):
                self.assertNotEqual("exact", compile_oracle_card(card, **options).status)


    def test_corpus_assurance_rechecks_the_printed_retained_dice_binding(self):
        from dataclasses import replace

        from quorune.compiler.target_effect_corpus_assurance import (
            TargetEffectAssuranceError, TargetEffectCorpusCollector,
        )

        card = self.db.lookup(BARBARIAN, fuzzy=False)
        ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile="commander_review")
        TargetEffectCorpusCollector().observe(card, ir)

        face, = ir.faces
        tampered_face = replace(face, nodes=tuple(
            replace(node, event="random.dice.rolled") if node.template_id == CLASS_DICE_TARGET_TEMPLATE else node
            for node in face.nodes
        ))
        with self.assertRaisesRegex(TargetEffectAssuranceError, "printed retained dice trigger"):
            TargetEffectCorpusCollector().observe(card, replace(ir, faces=(tampered_face,)))
