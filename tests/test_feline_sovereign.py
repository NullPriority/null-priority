"""Grouped Cat combat damage binds the actual player's optional permanent target."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.controlled_subtype_damage_batch import (
    COMBAT_EVENT, DAMAGED_PLAYER_DESTROY_CAPABILITY, controlled_subtype_damage_node_capabilities,
)
from scripts.build_test_database import build_fixture_database


SOVEREIGN = "Feline Sovereign"


class FelineSovereignTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "feline-sovereign-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            cards = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in cards}
            ids = {card["oracle_id"] for card in cards}
            document["cards"] = cards
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "feline-sovereign.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SOVEREIGN, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_feline_sovereign_groups_per_player_and_binds_the_battlefield_target_before_resolution(self):
        game = self.session(12050603)
        source = self.add(game.engine, SOVEREIGN, ref="feline-observer")
        artifact = self.add(game.engine, "Sol Ring", seat="B", ref="feline-player-b-artifact")
        enchantment = self.add(game.engine, "Fervor", seat="C", ref="feline-player-c-enchantment")
        untouched = self.add(game.engine, "Sol Ring", seat="D", ref="feline-player-d-artifact")
        other_type = self.add(game.engine, "Grizzly Bears", seat="B", ref="feline-player-b-creature")
        attacks = []
        for index, defender in enumerate(("B", "B", "C")):
            ref, = game.engine.create_token("A", name=f"Witness Cat {index}", characteristics={
                "type_line": "Token Creature — Cat", "power": "1", "toughness": "1",
            })
            cat = game.engine._resolve_object("A", ref, zones={"battlefield"})
            cat.acquired_control_turn_count = -1
            attacks.append((cat, defender))
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, attacks)
        self.until(game, lambda current: current.state.pending_decision.kind in {"trigger.order", "semantic.target"})
        if game.state.pending_decision.kind == "trigger.order":
            batch, = game.state.pending_trigger_batches
            group, = batch.groups
            self.assertEqual(2, len(group.items))
            result = game.act("pilot:A", {"action_id": "order", "triggers": [item.ref for item in group.items]})
            self.assertTrue(result.ok, result.summary)

        chosen = {}
        targets = {"B": artifact, "C": enchantment}
        for _ in range(2):
            self.until(game, lambda current: current.state.pending_decision.kind == "semantic.target")
            decision = game.packet("pilot:A", full=True)["decision"]["ctx"]
            trigger, = (item for item in game.state.stack if item.ref == decision["stack"])
            defender = trigger.context["target"]
            target = targets[defender]
            self.assertEqual((COMBAT_EVENT, source.object_id), (trigger.context["event"], trigger.source_object_id))
            self.assertEqual([target.ref], decision["target_schema"]["legal_refs"])
            before = authoritative_state_hash(game.state)
            for wrong in (untouched.ref, other_type.ref):
                result = game.act("pilot:A", {"action_id": "choose", "targets": [wrong]})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            game = self.replay(game, load=True)
            result = game.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
            self.assertTrue(result.ok, result.summary)
            chosen[defender] = trigger.context["amount"]
        self.assertEqual({"B": 4, "C": 2}, chosen)
        self.settle(game)
        self.assertEqual("graveyard", game.state.cards[artifact.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[enchantment.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[untouched.object_id].zone)
        self.replay(game, load=True)

    def test_feline_sovereign_kills_wrong_combat_group_and_target_relation_mutations(self):
        card = self.db.lookup(SOVEREIGN, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if node.event == COMBAT_EVENT)
        self.assertIn(DAMAGED_PLAYER_DESTROY_CAPABILITY, trigger.capability_dependencies)
        for old, new in (("combat damage", "damage"), ("one or more Cats", "one or more Dogs"),
                         ("that player controls", "you control")):
            mutation = replace(card, oracle_text=card.oracle_text.replace(old, new))
            with self.subTest(new=new):
                changed = compile_card(mutation)
                self.assertFalse(any(DAMAGED_PLAYER_DESTROY_CAPABILITY in node.capability_dependencies
                                     for face in changed.faces for node in face.nodes))
        targets = trigger.target_schema
        for mutated in ({**targets, "controller_seat": "$context.player"}, {**targets, "up_to": True}):
            self.assertEqual((), controlled_subtype_damage_node_capabilities(
                effects=trigger.effects, target_schema=mutated, mechanics=trigger.mechanics,
            ))
