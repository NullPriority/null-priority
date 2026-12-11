from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.linked_exile_return_shapes import SAGA_BUDGETED_GRAVEYARD_RETURN_CAPABILITY
from scripts.build_test_database import build_fixture_database


FRONT = "Joshua, Phoenix's Dominant"
BACK = "Phoenix, Warden of Fire"
CARD = FRONT + " // " + BACK


class SagaBudgetedGraveyardReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "saga-budgeted-graveyard-return.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/saga-budgeted-graveyard-return-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Budgeted terminal Saga return", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_last_chapter_requires_the_printed_budget_and_front_face_return(self):
        record = self.db.lookup(CARD, fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = (node for node in ir.faces[1].nodes if node.event == "saga.chapter.3")
                self.assertIn(SAGA_BUDGETED_GRAVEYARD_RETURN_CAPABILITY, node.capability_dependencies)
                self.assertEqual(6, node.target_schema["mana_value_total_max"])
                self.assertEqual("own_graveyard", node.target_schema["mana_value_total_scope"])
                self.assertEqual("you", node.target_schema["owner_relation"])
                altered = replace(record, faces=(
                    record.faces[0],
                    {**record.faces[1], "oracle_text": record.faces[1]["oracle_text"].replace("total mana value 6", "total mana value 5")},
                ))
                self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
                with patch("quorune.native_rules.native.native_saga_budgeted_graveyard_return_source", return_value=None):
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_proliferated_third_chapter_enforces_aggregate_budget_and_returns_the_front_face(self):
        for select in (False, True):
            with self.subTest(select=select):
                game = self.session(32210010 + int(select))
                source = self.add(game.engine, CARD, ref="phoenix-transforming-source")
                source.acquired_control_turn_count = -1
                plans = tuple(self.add(game.engine, "Contentious Plan", zone="hand", ref=f"phoenix-proliferate-{i}")
                              for i in range(2))
                low = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="phoenix-return-two")
                high = self.add(game.engine, "Hill Giant", zone="graveyard", ref="phoenix-return-four")
                too_many = self.add(game.engine, "Colossal Dreadmaw", zone="graveyard", ref="phoenix-budget-six")
                other = self.add(game.engine, "Grizzly Bears", zone="graveyard", seat="B", ref="phoenix-foreign-target")
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 5, "R": 1, "W": 1, "U": 2})
                self.checkpoint(game)
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                transform, = (row for row in actions if row["id"].startswith(f"activate:{source.ref}:"))
                transformed = game.act("pilot:A", {"action_id": transform["id"], "pay": "auto"})
                self.assertTrue(transformed.ok, transformed.summary)
                self.assertIsNone(self.resolve(game))
                phoenix = game.state.cards[source.object_id]
                self.assertEqual(BACK, phoenix.active_face)
                self.assertEqual(1, phoenix.counters["lore"])
                original = phoenix.logical_object_id
                for lore, plan in enumerate(plans, 2):
                    self.cast(game, "A", plan)
                    self.assertEqual("semantic.choice", self.resolve(game).kind)
                    paid = game.act("pilot:A", {"action_id": "choose", "objects": [phoenix.ref], "plan": "PROLIFERATE"})
                    self.assertTrue(paid.ok, paid.summary)
                    self.assertEqual(lore, game.state.cards[source.object_id].counters["lore"])
                    if lore == 2:
                        self.assertIsNone(self.resolve(game))
                pending = self.resolve(game)
                self.assertIsNotNone(pending, "The third chapter must offer its original targets")
                self.assertEqual("semantic.target", pending.kind)
                before = authoritative_state_hash(game.state)
                for invalid in ([low.ref, too_many.ref], [other.ref]):
                    self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": invalid}).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                self.target(game, "A", [low.ref, high.ref] if select else [])
                self.resolve_top(game)
                current = game.state.cards[source.object_id]
                self.assertEqual(FRONT, game.engine.display_name(current.object_id))
                self.assertEqual("battlefield", current.zone)
                self.assertNotEqual(original, current.logical_object_id)
                self.assertFalse(current.counters)
                for card in (low, high):
                    returned = game.state.cards[card.object_id]
                    self.assertEqual("battlefield" if select else "graveyard", returned.zone)
                    self.assertFalse(returned.tapped)
                for card in (other, too_many):
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                self.replay(game, load=True)
