import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_fixed_zone_cast_lifecycles as fixture
from tests import test_impl247_22 as gift_fixture
from quorune.cast_lifecycles import (
    FixedZoneCastDesignation, compile_fixed_cast_lifecycle, current_fixed_zone_cast_designation,
    fixed_zone_cast_designation,
)
from quorune.compiled_cast_lifecycles import selected_sneak_cost, compiled_sneak_timing_permissions
from quorune.errors import GameRuleError
from quorune.gift_card_model import GiftCardPromise, GiftKind
from quorune.model import GameState
from quorune.rules.casting.gift_card_costs import expand_gift_card_costs, validate_gift_commit
from quorune.rules.casting.lifecycle_costs import foretold_stack_context
from quorune.rules.gift_card_spells import deliver_gift
from quorune.rules.staged_cast_lifecycles import PlotOrigin, build_staged_cast_offer, commit_staged_cast_lifecycle
from quorune.zone_object_state import mark_foretold_by_effect


class StageTests(unittest.TestCase):
    _runtime = fixture.FixedZoneCastLifecycleRuntimeTests
    setUpClass = classmethod(_runtime.setUpClass.__func__)
    tearDownClass = classmethod(_runtime.tearDownClass.__func__)
    session = _runtime.session
    add_card = _runtime.add_card
    prepare_main = staticmethod(_runtime.prepare_main)
    del _runtime

    def test_unpriced(self):
        session = self.session(28531, players=3)
        engine = session.engine
        self.prepare_main(session)
        card = self.add_card(session, name="Island", ref="F1", zone="exile", seat="A", register=False)
        engine.state.timestamp_sequence = card.zone_timestamp
        turn = engine.state.turn_sequence
        mark_foretold_by_effect(card, turn_sequence=turn, viewers=engine.seats)
        self.assertFalse(any(event.code == "card.foretell" for event in engine.state.events))
        restored = GameState.from_dict(engine.state.to_dict())
        card = restored.cards[card.object_id]
        view = session.projector._obj(card, "pilot:C")
        self.assertEqual((True, card.zone_timestamp, "?"), (view["foretold"], view["foretell_order"], view["n"]))
        self.assertNotIn("foretell_cost", view)
        self.assertEqual(card.known_to, ["A"])
        raw = current_fixed_zone_cast_designation(card).to_dict()
        with self.assertRaises(ValueError):
            FixedZoneCastDesignation.from_dict(dict(raw, schema_version=1))
        restored.turn_sequence += 1
        self.assertIsNone(fixed_zone_cast_designation(restored, card, actor="A"))
        self.assertEqual(foretold_stack_context(card), {"was_foretold": True})
        line = "Foretell {U}"
        spec = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
        mark_foretold_by_effect(card, turn_sequence=turn, viewers=engine.seats, spec=spec)
        self.assertEqual(fixed_zone_cast_designation(restored, card, actor="A").lifecycle, spec)
        self.assertIsNone(fixed_zone_cast_designation(restored, card, actor="B"))
        card.zone_change_counter += 1
        self.assertEqual(foretold_stack_context(card), {})

    def test_plot_payment(self):
        session = self.session(28532, players=3)
        engine = session.engine
        card = self.add_card(session, name="Plot Lifecycle Fixture", ref="P2", zone="graveyard")
        engine.state.players["A"].mana_pool.update({"C": 2, "R": 1})
        self.prepare_main(session)
        grant = PlotOrigin("A", card.logical_object_id, "graveyard", engine.state.turn_sequence, "fixture")
        with patch.object(type(engine.turn_priority), "plot_origins", create=True, return_value=(grant,)) as producer:
            offer = build_staged_cast_offer(engine, "A", card)

            def expire(*args, **kwargs):
                producer.return_value = ()
                return SimpleNamespace(spent={}, activations=[])

            with patch.object(type(engine), "_pay_for_cost", side_effect=expire), self.assertRaisesRegex(
                GameRuleError, "permission changed during payment"
            ):
                commit_staged_cast_lifecycle(engine, seat="A", response=offer.to_dict())
            self.assertEqual(card.zone, "graveyard")

    def test_sneak_choice(self):
        state = SimpleNamespace(active_player="A", phase="combat", step="declare_blockers",
                                combat=SimpleNamespace(blockers_declared=True))
        host = SimpleNamespace(state=state)
        card = SimpleNamespace(zone="exile", owner="B")
        line = "Sneak {B}"
        spec = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
        option = spec.fixed_cost_option()
        self.assertTrue(selected_sneak_cost(option))
        self.assertFalse(selected_sneak_cost({"id": "sneak"}))
        self.assertFalse(selected_sneak_cost(dict(option, fixed_cast_lifecycle_fingerprint="stale")))
        with patch("quorune.compiled_cast_lifecycles.compiled_fixed_cast_lifecycle_spec", return_value=spec):
            self.assertTrue(compiled_sneak_timing_permissions(host, card, actor="A"))
            self.assertFalse(compiled_sneak_timing_permissions(host, card, actor="B"))
            state.combat.blockers_declared = False
            self.assertFalse(compiled_sneak_timing_permissions(host, card, actor="A"))


class GiftTests(unittest.TestCase):
    setUp = gift_fixture.GiftSpellBoundaryTests.setUp
    prepare = gift_fixture.GiftSpellBoundaryTests.prepare

    def test_active_roster(self):
        self.host.active_seats = ("A", "B", "B", "Z", "C")
        options = expand_gift_card_costs(self.host, "A", self.program, [{"id": "normal"}],
                                         suppress_source_costs=False)
        self.assertEqual(options, self.options)
        validate_gift_commit(self.host, "A", self.program, options[1])
        del self.host.state.players["B"]
        with self.assertRaises(ValueError):
            validate_gift_commit(self.host, "A", self.program, options[1])
        with self.assertRaises(ValueError):
            self.prepare()
        self.host._dispatch_semantic_event.assert_not_called()

    def test_token_boundary(self):
        for kind, species in ((GiftKind.FOOD, "Food"), (GiftKind.TREASURE, "Treasure"),
                              (GiftKind.OCTOPUS, "Octopus")):
            with self.subTest(kind=kind):
                promise = GiftCardPromise("C")
                effect, = deliver_gift(self.host, promise, kind)
                self.assertEqual(("create_token", "C", 1), (effect["op"], effect["controller"], effect["quantity"]))
                traits = effect["characteristics"]
                self.assertIn(species, traits["type_line"])
                if species == "Octopus":
                    self.assertEqual((["U"], "8", "8"), (traits["colors"], traits["power"], traits["toughness"]))
                self.assertEqual(deliver_gift(self.host, GiftCardPromise(None), kind), [])
                with patch.object(self.host, "active_seats", ("A", "B")):
                    self.assertEqual(deliver_gift(self.host, promise, kind), [])
