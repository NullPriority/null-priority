from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.record import authoritative_state_hash
from scripts.build_test_database import build_fixture_database


class EnlistScryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "enlist-scry.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/enlist-scry-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Paid enlist scry", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_enlist_observer_keeps_its_source_and_exact_scry_result(self):
        record = self.db.lookup("Guardian of New Benalia", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        observer, = (node for node in ir.faces[0].nodes if node.event == "combat.enlist")
        self.assertEqual({"field": "card", "op": "eq", "value": "$source.ref"}, observer.event_condition)
        self.assertIn("combat.attack.enlist", observer.capability_dependencies)
        for before, after in (("this creature enlists", "another creature enlists"),
                              ("scry 2", "scry X"), ("scry 2", "scry 2, then draw a card")):
            with self.subTest(after=after):
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_only_paid_enlist_queues_separate_growth_and_private_scry_in_either_order(self):
        for index, mode in enumerate(("decline", "forward", "reverse")):
            with self.subTest(mode=mode):
                game = self.session(3374700 + index)
                source = self.add(game.engine, "Guardian of New Benalia")
                donor = self.add(game.engine, "Grizzly Bears")
                source.acquired_control_turn_count = donor.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                self.until(game, lambda s: s.state.pending_decision is not None
                           and s.state.pending_decision.kind == "combat.attackers")
                attack = {"action_id": "attack", "attackers": {source.ref: "B"}}
                if mode == "decline":
                    self.assertTrue(game.act("pilot:A", attack).ok)
                    self.assertFalse(game.state.cards[donor.object_id].tapped)
                    self.assertEqual(0, self.trigger_count(game, source))
                    self.replay(game, load=True)
                    continue
                snapshot = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", {**attack, "enlist": {source.ref: source.ref}}).ok)
                self.assertEqual(snapshot, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {**attack, "enlist": {source.ref: donor.ref}})
                self.assertTrue(result.ok, result.summary)
                self.assertTrue(game.state.cards[donor.object_id].tapped)
                self.assertEqual("trigger.order", game.state.pending_decision.kind)
                refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
                self.assertEqual(2, len(refs))
                if mode == "reverse":
                    refs.reverse()
                self.assertTrue(game.act("pilot:A", {"action_id": "order", "triggers": refs}).ok)
                self.assertEqual(2, self.trigger_count(game, source))
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                cards = decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
                self.assertEqual(2, len(cards))
                self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "cards": {"top": cards, "bottom": []}})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, sum(event.code == "library.scry" for event in game.state.events))
                data = game.engine._effective_card_data(game.state.cards[source.object_id])
                self.assertEqual(4, int(data["power"]))
                self.replay(game, load=True)
