"""One scheduled opponent life loss with zero or one announced counter target."""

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
from quorune.rules.upkeep_player_loss_counter import (
    CAPABILITY, upkeep_player_loss_node_capabilities, upkeep_player_loss_targets,
)
from scripts.build_test_database import build_fixture_database


CONSTRICTOR = "Persistent Constrictor"


class UpkeepPlayerLossCounterTests(InheritedNativeFixture, unittest.TestCase):
    def enter_upkeep_from_untap(self, game, seat):
        from test_scheduled_player_triggers import ScheduledPlayerTriggerRuntimeTests

        return ScheduledPlayerTriggerRuntimeTests.enter_upkeep_from_untap(self, game, seat)

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "upkeep-player-loss-counter-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "upkeep-player-loss.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(CONSTRICTOR, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_persistent_constrictor_preserves_no_target_and_drops_both_results_on_a_stale_target(self):
        for index, mode in enumerate(("zero", "chosen", "stale")):
            with self.subTest(mode=mode):
                game = self.session(311515 + index)
                source = self.add(game.engine, CONSTRICTOR, ref="constrictor-source")
                same = self.add(game.engine, "Grizzly Bears", seat="B", ref="constrictor-upkeep-creature")
                other = self.add(game.engine, "Grizzly Bears", seat="C", ref="constrictor-other-creature")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="constrictor-answer")
                self.assert_closed(game, source)
                island = self.add(game.engine, "Island", seat="B", ref="constrictor-island")
                self.enter_upkeep_from_untap(game, "B")
                self.until(game, lambda current: current.state.pending_decision is not None
                           and current.state.pending_decision.kind == "semantic.target")
                before = authoritative_state_hash(game.state)
                rejected = game.act("pilot:A", {"action_id": "choose", "targets": [other.ref]})
                self.assertFalse(rejected.ok, rejected.summary)
                self.assertEqual(before, authoritative_state_hash(game.state))
                selected = [] if mode == "zero" else [same.ref]
                result = game.act("pilot:A", {"action_id": "choose", "targets": selected})
                self.assertTrue(result.ok, result.summary)
                if mode == "stale":
                    self.priority(game, "B")
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    mana, = (row for row in actions if row.get("mana_ability") and island.ref in row["id"])
                    tapped = game.act("pilot:B", {"action_id": mana["id"], "pay": "auto"})
                    self.assertTrue(tapped.ok, tapped.summary)
                    self.cast_for(game, "B", bounce, [same.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[same.object_id].zone)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(40 if mode == "stale" else 39, game.state.players["B"].life)
                self.assertEqual(40, game.state.players["C"].life)
                self.assertEqual(int(mode == "chosen"), game.state.cards[same.object_id].counters.get("-1/-1", 0))
                self.assertFalse(game.state.cards[other.object_id].counters)
                self.replay(game, load=True)

    def test_persistent_constrictor_kills_target_scope_and_result_mutations(self):
        row = self.db.lookup(CONSTRICTOR, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(row)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "step.begin")
        self.assertEqual(upkeep_player_loss_targets(), trigger.target_schema)
        self.assertIn(CAPABILITY, trigger.capability_dependencies)
        self.assertNotEqual("exact", compile_card(replace(
            row, oracle_text=row.oracle_text.replace("they control", "you control"),
        )).status)
        life, counter = trigger.effects
        for effects, schema in ((({**life, "player": "$controller"}, counter), trigger.target_schema),
                                ((life, {**counter, "counter": "+1/+1"}), trigger.target_schema),
                                (trigger.effects, {**trigger.target_schema, "up_to": True})):
            self.assertEqual((), upkeep_player_loss_node_capabilities(effects, schema, trigger.mechanics))
