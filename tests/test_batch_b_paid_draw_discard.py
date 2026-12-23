"""Original ordered paid-stat, private discard, and replay witnesses."""

import scenario_protocol_fixture as scenario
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
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


_QUARTERMASTER = ("{1}, {T}, Sacrifice another creature: You draw cards equal to the sacrificed creature's toughness, "
                  "then you discard cards equal to the sacrificed creature's power.")


class PaidDrawDiscardWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "quartermasters-ledger.json"
        metadata = {"mana_cost": "{W}", "cmc": 1, "colors": ["W"], "color_identity": ["W"],
                    "layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"}}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000901147", "name": "Ledger Quartermaster",
             "type_line": "Creature — Scout", "power": "1", "toughness": "3", "oracle_text": _QUARTERMASTER},
            {"oracle_id": "00000000-0000-4000-8000-000000901148", "name": "Heavy Courier",
             "type_line": "Creature — Scout", "power": "2", "toughness": "4", "oracle_text": ""},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**metadata, **row} for row in cards]}), encoding="utf-8")
        path = folder / "quartermasters-ledger.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Ledger Quartermaster", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_compiler_uses_toughness_for_draw_and_power_for_the_next_discard(self):
        ir = compile_oracle_card(self.db.lookup("Ledger Quartermaster"), capability_registry=self.registry,
            capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        ability, = (node for node in ir.faces[0].nodes if node.event == "activate")
        draw, discard = ability.effects
        self.assertEqual(("draw", "choose_cards_apnap"), (draw["op"], discard["op"]))
        self.assertEqual(("toughness", "power"), (draw["count"]["characteristic"], discard["count"]["characteristic"]))
        self.assertEqual("paid_activation_creature_stat", discard["count"]["origin"])
        self.assertFalse(ability.target_schema)

    def test_damage_free_sacrifice_uses_its_last_stats_and_the_draw_precedes_the_private_discard(self):
        game = self.session(901147)
        source = self.add(game.engine, "Ledger Quartermaster")
        cost = self.add(game.engine, "Heavy Courier", ref="PAID-COURIER")
        foreign = self.add(game.engine, "Heavy Courier", seat="C", ref="FOREIGN-COURIER")
        source.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game, source, mana={"C": 1})
        action, = [entry["id"] for entry in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                   if entry["id"].startswith("activate:" + source.ref + ":")]
        before = authoritative_state_hash(game.state)
        for bad in (source.ref, foreign.ref):
            rejected = game.act("pilot:A", {"action_id": action, "cost_objects": [bad], "pay": "auto"})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        original_hand = set(game.state.players["A"].zones["hand"])
        accepted = game.act("pilot:A", {"action_id": action, "cost_objects": [cost.ref], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("graveyard", game.state.cards[cost.object_id].zone)
        self.assertEqual("choice.apnap", self.resolve(game).kind)
        drawn = set(game.state.players["A"].zones["hand"]) - original_hand
        self.assertEqual(4, len(drawn))
        picked = [game.state.cards[object_id].ref for object_id in sorted(drawn)[:2]]
        self.assertNotIn(picked[0], json.dumps(game.packet("pilot:C", full=True)))
        game = self.replay(game, load=True)
        snapshot = authoritative_state_hash(game.state)
        too_few = game.act("pilot:A", {"action_id": "choose", "cards": picked[:1]})
        self.assertFalse(too_few.ok)
        self.assertEqual(snapshot, authoritative_state_hash(game.state))
        discarded = game.act("pilot:A", {"action_id": "choose", "cards": picked})
        self.assertTrue(discarded.ok, discarded.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(len(original_hand) + 2, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_mutation_using_power_for_draw_changes_the_actual_hand(self):
        from quorune.activation_paid_characteristic_model import resolve_activation_paid_creature_stat

        def pay_power(item, characteristic):
            return resolve_activation_paid_creature_stat(item, "power")

        with patch("quorune.activation_paid_characteristic_model.resolve_activation_paid_creature_stat",
                   side_effect=pay_power) as changed:
            with self.assertRaisesRegex(AssertionError, "4 != 2"):
                self.test_damage_free_sacrifice_uses_its_last_stats_and_the_draw_precedes_the_private_discard()
        self.assertGreater(changed.call_count, 0)
