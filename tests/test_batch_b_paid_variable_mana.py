"""Original restricted combination, committed payment and replay witnesses."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.scalar_effect_amount_model import PAID_SACRIFICE_MANA_VALUE_CONTEXT
from scripts.build_test_database import build_fixture_database


class PaidVariableManaWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "furnace-draft.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"}}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000901136", "name": "Furnace Draft",
             "type_line": "Instant", "mana_cost": "{1}", "cmc": 1, "colors": [], "color_identity": ["B", "R"],
             "oracle_text": "As an additional cost to cast this spell, sacrifice a creature.\n"
                 "Add X mana in any combination of {R} and {B}, where X is equal to the sacrificed creature's mana value."},
            {"oracle_id": "00000000-0000-4000-8000-000000901137", "name": "Volcanic Cargo",
             "type_line": "Artifact Creature — Golem", "mana_cost": "{3}", "cmc": 3, "colors": [],
             "color_identity": [], "power": "2", "toughness": "4", "oracle_text": ""},
            {"oracle_id": "00000000-0000-4000-8000-000000901138", "name": "Hollow Ore",
             "type_line": "Artifact Creature — Golem", "mana_cost": "{0}", "cmc": 0, "colors": [],
             "color_identity": [], "power": "1", "toughness": "1", "oracle_text": ""},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        path = folder / "furnace.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Furnace Draft", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_actual_v3_combination_survives_compilation_and_independent_binding(self):
        ir = compile_oracle_card(self.db.lookup("Furnace Draft"), capability_registry=self.registry,
            capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        spell, = (node for node in ir.faces[0].nodes if node.event == "resolve")
        choice, = spell.effects
        self.assertEqual((3, "combination", ["B", "R"]),
                         (choice["schema_version"], choice["selection"], list(choice["colors"])))
        self.assertEqual("paid_sacrifice_mana_value", choice["amount"]["origin"])
        self.assertIsNone(spell.target_schema)

        session = self.session(901136)
        source = self.add(session.engine, "Furnace Draft", zone="hand")
        self.assert_closed(session, source)
        program, = session.engine.semantics.programs_for_oracle(source.oracle_id)
        for update in ({"colors": ["G", "R"]}, {"selection": "one_color"}, {"amount": 3}, {"source": "$target.0"}):
            too_broad = replace(program, effects=({**program.effects[0], **update},))
            binding = bind_semantic_program_runtime(too_broad, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], update)
        no_receipt = replace(program, cost_schema=None)
        self.assertFalse(bind_semantic_program_runtime(no_receipt, capability_registry=self.registry,
                         profile="commander_review")["strict"])

    def test_payment_receipt_offers_exact_mix_and_zero_auto_continues(self):
        for value, name in ((3, "Volcanic Cargo"), (0, "Hollow Ore")):
            with self.subTest(value=value):
                session = self.session(901137 + value)
                source = self.add(session.engine, "Furnace Draft", zone="hand")
                paid = self.add(session.engine, name, ref="FURNACE-PAID")
                foreign = self.add(session.engine, name, ref="FURNACE-FOREIGN", seat="C")
                self.assert_closed(session, source)
                self.prepare(session, mana={"C": 1})
                self.checkpoint(session)
                action = self.action(session, "A", source)
                command = {"action_id": action["id"], "sacrifice_cards": [paid.ref], "pay": "auto"}
                before = authoritative_state_hash(session.state)
                bad = session.act("pilot:A", {**command, "sacrifice_cards": [foreign.ref]})
                self.assertFalse(bad.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                accepted = session.act("pilot:A", command)
                self.assertTrue(accepted.ok, accepted.summary)
                parent = next(item for item in session.state.stack if item.card_object_id == source.object_id)
                self.assertEqual(value, parent.context[PAID_SACRIFICE_MANA_VALUE_CONTEXT]["mana_value"])
                self.assertEqual("graveyard", session.state.cards[paid.object_id].zone)

                choice = self.resolve(session)
                if value:
                    self.assertIsNotNone(choice)
                    session = self.replay(session, load=True)
                    before_choice = authoritative_state_hash(session.state)
                    for actor, mana in (("A", {"B": 1}), ("A", {"B": 2, "U": 1}), ("C", {"B": 2, "R": 1})):
                        denied = session.act("pilot:" + actor, {"action_id": "choose", "mana": mana})
                        self.assertFalse(denied.ok)
                        self.assertEqual(before_choice, authoritative_state_hash(session.state))
                    allocated = session.act("pilot:A", {"action_id": "choose", "mana": {"B": 2, "R": 1}})
                    self.assertTrue(allocated.ok, allocated.summary)
                    self.assertIsNone(self.resolve(session))
                else:
                    self.assertIsNone(choice)
                pool = session.state.players["A"].mana_pool
                self.assertEqual((2, 1) if value else (0, 0), (pool["B"], pool["R"]))
                self.replay(session, load=True)

    def test_mutation_zeroing_the_committed_amount_removes_the_payment_choice(self):
        with patch("quorune.scalar_effect_amounts._paid_sacrifice_mana_value", return_value=0) as changed:
            result = unittest.TestResult()
            self.__class__("test_payment_receipt_offers_exact_mix_and_zero_auto_continues").run(result)
        self.assertFalse(result.errors)
        self.assertTrue(any("unexpectedly None" in error for _, error in result.failures))
        self.assertGreater(changed.call_count, 0)
