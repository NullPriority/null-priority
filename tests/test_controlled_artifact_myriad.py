from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_equipped_myriad as equipped


class ControlledArtifactMyriadTests(InheritedNativeFixture, unittest.TestCase):
    myriad_grants = equipped.EquippedMyriadTests.myriad_grants
    assert_rejected = equipped.EquippedMyriadTests.assert_rejected
    equip = equipped.EquippedMyriadTests.equip

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "controlled-artifact-myriad.sqlite3"
        fixtures = ROOT / "tests" / "fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "equipped-myriad-cards.json", "controlled-artifact-myriad-cards.json",
            "legion-loyalty-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Controlled artifact myriad", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def create_copies(self, game, destinations):
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        chosen = game.act("pilot:A", {"action_id": "choose", "attacking": {"myriad:C": "create", "myriad:D": "create"}})
        self.assertTrue(chosen.ok, chosen.summary)
        placed = game.act("pilot:A", {"action_id": "choose", "attacking": destinations})
        self.assertTrue(placed.ok, placed.summary)

    def test_original_grants_live_myriad_to_source_and_only_qualified_controlled_members(self):
        game = self.session(618601)
        engine = game.engine
        squadron = self.add(engine, "Cybermen Squadron", zone="hand")
        receiver = self.add(engine, "Ornithopter")
        receiver.acquired_control_turn_count = -1
        receiver.counters["+1/+1"] = 1
        nonartifact = self.add(engine, "Grizzly Bears")
        legendary = self.add(engine, "Memnarch")
        opposing_artifact = self.add(engine, "Ornithopter", seat="B", ref="opponents-nonlegendary-artifact")
        remove = self.add(engine, "Disenchant", seat="B", zone="hand")
        hidden = self.add(engine, "Unsummon", seat="D", zone="hand", ref="concealed-squadron-response")
        for i in range(2):
            self.add(engine, "Generic Bound Plains", seat="B", ref=f"squadron-witness-land-{i}")
        walkers = {}
        for seat in ("B", "C"):
            walkers[seat], = engine.create_token(seat, name=f"{seat} Squadron walker",
                characteristics={"type_line": "Token Planeswalker — Test", "loyalty": "5"})
        self.assert_closed(game, squadron)
        self.prepare(game, mana={"C": 7})
        self.checkpoint(game)
        self.cast(game, "A", squadron)
        self.resolve_top(game)
        self.assertEqual(1, len(self.myriad_grants(game, squadron)))
        self.assertEqual(1, len(self.myriad_grants(game, receiver)))
        for card in (nonartifact, legendary, opposing_artifact):
            self.assertEqual([], self.myriad_grants(game, card))
        self.attack(game, [(receiver, walkers["B"])])
        occurrence, = (item for item in game.state.stack if item.source_object_id == receiver.object_id)
        self.assertEqual("B", occurrence.context["defending_player"])
        self.cast(game, "B", remove, [squadron.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[squadron.object_id].zone)
        self.assertEqual([], self.myriad_grants(game, receiver))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self.assert_rejected(game, "D", {"action_id": "choose", "attacking": {"myriad:C": "create", "myriad:D": "create"}})
        self.assert_rejected(game, "A", {"action_id": "choose", "attacking": {"myriad:B": "create"}})
        game = self.replay(game, load=True)
        self.create_copies(game, {"myriad:C:0": walkers["C"], "myriad:D:0": "D"})
        copies = [card for card in game.state.cards.values() if card.is_token and card.oracle_id == receiver.oracle_id]
        self.assertEqual(2, len(copies))
        self.assertEqual({walkers["C"], "D"}, {card.attacking for card in copies})
        for copy in copies:
            self.assertEqual(("A", True, {}, 0), (copy.controller, copy.tapped, copy.counters,
                                                  game.engine._numeric_stat(copy.object_id, "power")))
        self.assertFalse(game.state.stack)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.until(game, lambda state: state.state.phase == "postcombat_main")
        self.assertTrue(all(game.state.cards[copy.object_id].zone == "outside" for copy in copies))
        self.replay(game, load=True)

    def test_original_and_independent_equipment_grants_trigger_and_resolve_separately(self):
        game = self.session(618602)
        engine = game.engine
        self.add(engine, "Cybermen Squadron")
        receiver = self.add(engine, "Ornithopter")
        receiver.acquired_control_turn_count = -1
        blade = self.add(engine, "Blade of Selves")
        self.prepare(game, mana={"C": 4})
        self.checkpoint(game)
        self.equip(game, blade, receiver)
        self.assertEqual(2, len(self.myriad_grants(game, receiver)))
        self.attack(game, [(receiver, "B")])
        triggers = [item for item in game.state.stack if item.source_object_id == receiver.object_id]
        self.assertEqual(2, len(triggers))
        for _ in triggers:
            self.create_copies(game, {"myriad:C:0": "C", "myriad:D:0": "D"})
        copies = [card for card in game.state.cards.values() if card.is_token and card.oracle_id == receiver.oracle_id]
        self.assertEqual(["C", "C", "D", "D"], sorted(card.attacking for card in copies))
        self.assertFalse(game.state.stack)
        self.replay(game, load=True)

    def test_legion_loyalty_grants_all_controlled_creatures_myriad_and_queues_before_departure(self):
        game = self.session(618609)
        legion = self.add(game.engine, "Legion Loyalty", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", ref="legion-loyalty-attacking-bear")
        legend = self.add(game.engine, "Memnarch")
        opposing = self.add(game.engine, "Grizzly Bears", seat="B", ref="legion-loyalty-opposing-bear")
        destroy = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        private = self.add(game.engine, "Unsummon", seat="D", zone="hand", ref="legion-loyalty-private-spell")
        for index in range(2):
            self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"legion-loyalty-response-plains-{index}")
        bear.acquired_control_turn_count = -1
        self.assert_closed(game, legion)
        self.assert_closed(game, destroy)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 6, "W": 2})
        self.checkpoint(game)
        self.cast(game, "A", legion)
        self.resolve_top(game)
        for receiver in (bear, legend):
            self.assertEqual(1, len(self.myriad_grants(game, receiver)))
        self.assertEqual([], self.myriad_grants(game, opposing))
        self.attack(game, [(bear, "B")])
        trigger, = (item for item in game.state.stack if item.source_object_id == bear.object_id)
        self.assertEqual("B", trigger.context["defending_player"])
        self.cast(game, "B", destroy, [legion.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[legion.object_id].zone)
        self.assertEqual([], self.myriad_grants(game, bear))
        game = self.replay(game, load=True)
        self.create_copies(game, {"myriad:C:0": "C", "myriad:D:0": "D"})
        copies = [card for card in game.state.cards.values() if card.is_token and card.oracle_id == bear.oracle_id]
        self.assertEqual(["C", "D"], sorted(card.attacking for card in copies))
        self.assertTrue(all(card.tapped and card.controller == "A" for card in copies))
        self.assertFalse(game.state.stack)
        self.assertNotIn(private.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.until(game, lambda session: session.state.phase == "postcombat_main")
        self.assertTrue(all(game.state.cards[card.object_id].zone == "outside" for card in copies))
        self.replay(game, load=True)

    def test_legion_loyalty_compiles_the_original_myriad_child_without_artifact_or_legend_filter(self):
        from types import SimpleNamespace
        from quorune.compiler import granted_keyword_event_nodes

        record = self.db.lookup("Legion Loyalty", fuzzy=False)
        profile = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **profile)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        outer, child = ir.faces[0].nodes
        condition = outer.handlers[0]["condition"]
        self.assertEqual("source_controller", condition["target_controller"])
        self.assertEqual({"creature"}, set(condition["predicate"]["types_all"]))
        self.assertFalse(condition["predicate"].get("excluded_supertypes"))
        self.assertEqual("granted_triggered_ability", child.kind)
        disabled = SimpleNamespace(AbilityFragmentModels=SimpleNamespace(is_controlled_creature_myriad_grant=lambda _: False))
        with patch.object(granted_keyword_event_nodes, "native", disabled):
            self.assertNotEqual("exact", compile_oracle_card(record, **profile).status)

    def test_qualified_grant_binds_the_typed_predicate_and_original_myriad_child(self):
        card = self.db.lookup("Cybermen Squadron", fuzzy=False)
        profile = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        compiled = compile_oracle_card(card, **profile)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        outer, child = compiled.faces[0].nodes
        condition = outer.handlers[0]["condition"]
        self.assertEqual("source_controller", condition["target_controller"])
        self.assertEqual({"artifact", "creature"}, set(condition["predicate"]["types_all"]))
        self.assertEqual(("legendary",), tuple(condition["predicate"]["excluded_supertypes"]))
        self.assertFalse(condition["exclude_source"])
        self.assertEqual("granted_triggered_ability", child.kind)
        self.assertEqual("choose_myriad_token_destinations", child.effects[0]["op"])
        with patch("quorune.compiler.granted_keyword_event_nodes._nonlegendary_artifact_myriad", return_value=None):
            self.assertTrue(compile_oracle_card(card, **profile).material_residuals)
        wrong = replace(card, oracle_text=card.oracle_text.replace("artifact creatures", "artifact or creature permanents"))
        self.assertTrue(compile_oracle_card(wrong, **profile).material_residuals)
