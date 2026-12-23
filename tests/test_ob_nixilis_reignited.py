"""An opponent owns, controls, and loses life to Ob Nixilis's draw emblem."""

import scenario_protocol_fixture as scenario
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.emblem_program_model import (
    OPPONENT_DRAW_LOSS_EMBLEM_CAPABILITY, OPPONENT_DRAW_LOSS_EMBLEM_FIELD,
    opponent_draw_loss_emblem_target_schema,
)
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


SOURCE = "Ob Nixilis Reignited"
COMMANDER = "Generic Bound Commander"
FILLER = "Generic Bound Plains"


class ObNixilisReignitedTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        support["cards"] = [row for row in support["cards"] if row["name"] in {COMMANDER, FILLER}]
        support["rulings"] = []
        filtered = folder / "bound-support.json"
        filtered.write_text(json.dumps(support), encoding="utf-8")
        db = folder / "ob-nixilis.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/ob-nixilis-reignited-cards.json", filtered], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SOURCE, [DeckEntry(COMMANDER, 1, "commander"),
                                             DeckEntry(FILLER, 30)], [COMMANDER])

    def _order_emblem_triggers(self, game):
        decision = game.state.pending_decision
        if decision.kind != "trigger.order":
            return
        self.assertEqual(["B"], decision.actors)
        refs = [item.ref for batch in game.state.pending_trigger_batches for item in batch.items]
        result = scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "order", "triggers": refs})

    def test_ob_nixilis_gives_the_target_an_emblem_that_loses_life_for_any_players_draws(self):
        game = self.session(7183783)
        walker = self.add(game.engine, SOURCE, ref="ob-nixilis-source")
        foreign_draw = self.add(game.engine, "Divination", zone="hand", ref="ob-nixilis-foreign-draw")
        own_draw = self.add(game.engine, "Think Twice", seat="B", zone="hand", ref="ob-nixilis-owner-draw")
        walker.counters["loyalty"] = 8
        self.assert_closed(game, walker)
        self.prepare(game, mana={"C": 2, "U": 1})
        game.state.players["B"].mana_pool.update({"C": 1, "U": 1})
        self.checkpoint(game)
        ability, = (row for row in game.engine._activated_abilities(walker) if row.loyalty_delta == -8)
        command = {"action_id": f"activate:{walker.ref}:{ability.ability_id}", "targets": ["B"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {**command, "targets": ["A"]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = scenario.accepted_action(self, game.act, "pilot:A", command)
        self.settle(game)
        emblem, = (card for card in game.state.cards.values() if card.object_kind == "emblem")
        self.assertEqual(("B", "B", "command"), (emblem.owner, emblem.controller, emblem.zone))
        self.assertEqual("graveyard", game.state.cards[walker.object_id].zone)

        self.cast_for(game, "A", foreign_draw)
        self.resolve_top(game)
        self._order_emblem_triggers(game)
        self.assertEqual(2, self.trigger_count(game, emblem))
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual(36, game.state.players["B"].life)
        self.assertEqual(40, game.state.players["A"].life)

        self.cast_for(game, "B", own_draw)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, emblem))
        self.settle(game)
        self.assertEqual(34, game.state.players["B"].life)
        self.assertEqual([40, 40], [game.state.players[seat].life for seat in "CD"])
        self.replay(game, load=True)

    def test_ob_nixilis_requires_the_exact_opponent_target_and_draw_loss_child(self):
        import _quorune_rules_native as native

        card = self.db.lookup(SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        emblem, = (node for node in ir.faces[0].nodes
                   if node.kind == "activated_ability" and OPPONENT_DRAW_LOSS_EMBLEM_CAPABILITY in node.capability_dependencies)
        self.assertEqual(opponent_draw_loss_emblem_target_schema(), emblem.target_schema)
        effect, = emblem.effects
        self.assertEqual(1, effect[OPPONENT_DRAW_LOSS_EMBLEM_FIELD])
        self.assertEqual("$target.0", effect["controller"])
        changed = replace(card, oracle_text=card.oracle_text.replace("you lose 2 life", "that player loses 2 life"))
        changed_ir = compile_oracle_card(changed, **options)
        self.assertFalse(any(OPPONENT_DRAW_LOSS_EMBLEM_CAPABILITY in node.capability_dependencies
                             for node in changed_ir.faces[0].nodes))
        compiler = native.OutcomeTemplates

        class WithdrawOpponentEmblem:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def target_opponent_draw_loss_emblem_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawOpponentEmblem()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
