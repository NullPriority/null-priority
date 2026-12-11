"""Coalition Relic pays mana only for charge counters its trigger removes."""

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
from quorune.rules.first_main_charge_removal_mana import (
    CAPABILITY, FIELD, first_main_charge_mana_node_capabilities,
)
from scripts.build_test_database import build_fixture_database


RELIC = "Coalition Relic"


class CoalitionRelicChargeManaTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "coalition-relic-charge-mana-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "coalition-relic.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(RELIC, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_coalition_relic_removes_charge_before_allocating_different_colors_and_checks_departure(self):
        from test_scheduled_player_triggers import ScheduledPlayerTriggerRuntimeTests

        for remove_source in (False, True):
            with self.subTest(remove_source=remove_source):
                game = self.session(311948 + int(remove_source))
                relic = self.add(game.engine, RELIC, ref="coalition-source")
                relic.counters.update({"charge": 2, "other": 1})
                response = self.add(game.engine, "Disenchant", seat="B", zone="hand", ref="coalition-response")
                lands = [self.add(game.engine, "Plains", seat="B", ref=f"coalition-opponent-land-{i}")
                         for i in range(2)]
                self.assert_closed(game, relic)
                ScheduledPlayerTriggerRuntimeTests.enter_upkeep_from_untap(self, game, "A")
                self.until(game, lambda current: self.trigger_count(current, relic) == 1)
                self.assertEqual("precombat_main", game.state.phase)
                if remove_source:
                    self.priority(game, "B")
                    for land in lands:
                        actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                        mana, = (row for row in actions if row.get("mana_ability") and land.ref in row["id"])
                        result = game.act("pilot:B", {"action_id": mana["id"], "pay": "auto"})
                        self.assertTrue(result.ok, result.summary)
                    self.cast_for(game, "B", response, [relic.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[relic.object_id].zone)
                game = self.replay(game, load=True)
                decision = self.resolve(game)
                if remove_source:
                    self.assertIsNone(decision)
                    self.assertFalse(sum(game.state.players["A"].mana_pool.values()))
                else:
                    self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                    self.assertEqual({"other": 1}, game.state.cards[relic.object_id].counters)
                    self.assertFalse(sum(game.state.players["A"].mana_pool.values()))
                    before = authoritative_state_hash(game.state)
                    rejected = game.act("pilot:A", {"action_id": "choose", "mana": {"G": 3}})
                    self.assertFalse(rejected.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", {"action_id": "choose", "mana": {"G": 1, "U": 1}})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual((1, 1, 2), (
                        game.state.players["A"].mana_pool["G"], game.state.players["A"].mana_pool["U"],
                        sum(game.state.players["A"].mana_pool.values()),
                    ))
                self.replay(game, load=True)

    def test_coalition_relic_kills_wrong_counter_and_receipt_version_mutations(self):
        card = self.db.lookup(RELIC, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(card)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "step.begin")
        self.assertIn(CAPABILITY, trigger.capability_dependencies)
        changed = replace(card, oracle_text=card.oracle_text.replace("for each charge counter removed", "for each counter removed"))
        self.assertNotEqual("exact", compile_card(changed).status)
        effect, = trigger.effects
        for mutated in ({**effect, "counter": "lore"}, {**effect, FIELD: True}):
            self.assertEqual((), first_main_charge_mana_node_capabilities(
                effects=(mutated,), target_schema=None, mechanic_ids=trigger.mechanics,
            ))
