from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import test_source_chosen_triggered_mana as chosen
from test_closure273_join_mana import Host
from quorune.errors import GameRuleError
from quorune.mana_activation import complete_mana_plan_activations, validate_mana_plan_steps
from quorune.mana_ability_runtime import _independent_land_mana_types, land_mana_outputs
from quorune.mana_provenance import ManaProvenanceError, mana_origin_lots
from quorune.mana_restrictions import spell_mana_spend_context
from quorune.triggered_mana_model import TRIGGERED_MANA_OPTION_FIELD


class CostTests(TestCase):
    def test_repair283_cost_CostTests_preflight(self):
        first = {"source": "one", "bundle": {"R": 1}}
        price = {"ability_id": "ability", "cost_option": "one", "payment": {"R": 1}}
        validate_mana_plan_steps([first, dict(first, input=price)])
        for extra in ({"input": dict(price, payment={"R": True})},
                      {TRIGGERED_MANA_OPTION_FIELD: "[]"}):
            host = Mock()
            with self.assertRaises(GameRuleError):
                complete_mana_plan_activations(host, "A", [first, {"source": "two", **extra}])
            host._resolve_object.assert_not_called()

    def test_devotion(self):
        quantity = SimpleNamespace(chosen_devotion=True, colors=("G", "U"))
        with patch("quorune.mana_ability_runtime.public_quantity_output", return_value=quantity), patch(
            "quorune.devotion.current_devotion", side_effect=lambda h, s, colors: 2 if colors == ("G",) else 0
        ):
            for count, expected in ((0, {"G"}), (1, {"C"})):
                result = _independent_land_mana_types(
                    None, "A", None, SimpleNamespace(dynamic_mana_output=None), legacy=False, production=((2,), count),
                )
                self.assertEqual(expected, result)

    def test_repair283_cost_CostTests_incarnation(self):
        host = Host()
        player = host.state.players["A"]
        host.state.stack = [SimpleNamespace(
            ref="ability", kind="triggered_ability", source_object_id="producer",
            context={"source_logical_object_id": "old"},
        )]
        bundle, = land_mana_outputs({"R": 1}, (3,), 0)
        with self.assertRaises(ManaProvenanceError):
            host._add_mana_to_pool("A", bundle, source_ref="ability", producer_identity=("producer", "new"))
        self.assertFalse(player.mana_pool)
        host._add_mana_to_pool("A", bundle, source_ref="ability", restriction="legendary_spell_uncounterable")
        host.state.stack.clear()
        with patch("quorune.mana_provenance._mark_uncounterable_spell_payment") as mark:
            with self.assertRaises(ManaProvenanceError):
                host._apply_mana_spend("A", {"R": 1}, spell_mana_spend_context("Instant"))
            mark.assert_not_called()
            for amount in (2, 1):
                lot, = mana_origin_lots(player)
                self.assertEqual(("producer", "old"), lot.producer_identity)
                host._apply_mana_spend("A", {"R": amount}, spell_mana_spend_context("Legendary Creature"))
            self.assertEqual(3, mark.call_count)
        self.assertFalse(mana_origin_lots(player))

    def test_bonus(self):
        fixture = chosen.SourceChosenTriggeredManaTests()
        fixture.setUpClass()
        self.addCleanup(fixture.temporary.cleanup)
        self.addCleanup(fixture.db.close)
        game = fixture.session(76231204)
        provider = fixture.add(game.engine, "Gauntlet of Power", zone="hand")
        mountain = fixture.add(game.engine, "Mountain", seat="B")
        island = fixture.add(game.engine, "Island", seat="B")
        fixture.start(game, provider, mana={"C": 5})
        fixture.cast(game, "A", provider)
        fixture.choose_color(game, "R")
        fixture.activate_land(game, island, {"U": 1})
        self.assertFalse(any(e.code == "mana.triggered" for e in game.state.events))
        fixture.activate_land(game, mountain, {"R": 1})
        current = game.state.cards[provider.object_id]
        self.assertEqual(2, game.state.players["B"].mana_pool["R"])
        for state in (game.state, fixture.replay(game, load=True).state):
            bonus, = (lot for lot in mana_origin_lots(state.players["B"]) if lot.source_ref == current.ref)
            self.assertEqual((current.object_id, current.logical_object_id), bonus.producer_identity)
            self.assertEqual((("R", 1),), bonus.bundle)
            self.assertFalse(state.stack)
            self.assertFalse(state.pending_trigger_batches)
