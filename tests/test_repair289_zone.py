import unittest
from dataclasses import replace

from common import keep_all, load_assets, make_session
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.control_effects import change_control
from quorune.errors import GameRuleError, StateInvariantError
from quorune.phasing import phase_out_permanent
from quorune.trigger_processing import capture_prior_observers, dispatch_prior_events
from quorune.zone_trigger_events import ZoneChangeOccurrence
from quorune.zone_trigger_processing import dispatch_zone_change_occurrence


class Zone(unittest.TestCase):
    def setUp(self):
        db, first, second = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, first, second, players=2, seed=6036001)
        keep_all(session)
        engine = self.engine = session.engine
        self.card = next(c for c in engine.state.cards.values() if c.owner == "A" and not c.is_commander
                         and "creature" in engine._type_parts(str(engine._effective_card_data(c).get("type_line") or ""))[0])
        engine.move_card(self.card.object_id, "battlefield", controller="A")

    def delay(self, event, **condition):
        return self.engine.schedule_delayed_trigger(
            controller="B", label="Prior", event_kind=event, condition=condition,
            stack_template={"label": "Prior"})

    def test_repair289_zone_Zone_control(self):
        event = "permanent.control_lost"
        prior = self.delay(event, controller="A", new_controller="B")
        wrong = self.delay(event, controller="B")
        change_control(self.engine, self.card.object_id, "A", reason="unchanged")
        self.assertTrue(prior.active)
        change_control(self.engine, self.card.object_id, "B", reason="transfer")
        self.assertFalse(prior.active)
        self.assertTrue(wrong.active)
        self.assertEqual("B", self.card.controller)

    def test_phase(self):
        event = "permanent.phases_out"
        prior = self.delay(event, controller="A", indirect=False)
        wrong = self.delay(event, indirect=True)
        identity = ContinuousObjectIdentity(self.card.object_id, self.card.logical_object_id)
        phase_out_permanent(self.engine, identity, actor="A", reason="phase")
        self.assertTrue(self.card.phased_out)
        self.assertFalse(prior.active)
        self.assertTrue(wrong.active)

    def test_repair289_zone_Zone_group(self):
        event = "permanent.phases_out"
        prior = self.delay(event)
        before = capture_prior_observers(self.engine, event)
        late = self.delay(event)
        pending = []
        with self.assertRaises(GameRuleError):
            dispatch_prior_events(self.engine, before, event, ({"card": "C1"}, {"card": "C2"}),
                                  trigger_batch=pending)
        self.assertEqual([], pending)
        self.assertTrue(prior.active)
        dispatch_prior_events(self.engine, before, event, ({"card": "C1"},), trigger_batch=pending)
        self.assertEqual([prior.ref], [item.context["delayed_trigger_ref"] for item in pending])
        self.assertTrue(late.active)

    def test_predecessor(self):
        card = self.card
        original = card.logical_object_id
        self.engine.move_card(card.object_id, "hand")
        move = ZoneChangeOccurrence(card.object_id, card.ref, card.owner, "battlefield", "hand",
                                    "A", "A", original, card.logical_object_id, card.zone_change_counter,
                                    card.is_token, card.is_card_object, {}, {})
        for stale in (replace(move, previous_logical_object_id=card.logical_object_id),
                      replace(move, previous_logical_object_id="other@1")):
            with self.assertRaises(StateInvariantError):
                dispatch_zone_change_occurrence(self.engine, stale, card, departure_sources=(),
                                                departure_source_zones={}, departure_source_characteristics={},
                                                trigger_batch=[])

    def test_extra_upkeep(self):
        from tests.test_additional_beginning_phases import AdditionalBeginningPhasesTests as Fixture

        Fixture.setUpClass()
        self.addCleanup(Fixture.temporary.cleanup)
        self.addCleanup(Fixture.db.close)
        fixture = Fixture()
        game = fixture.session(50008001)
        fixture.prepare(game)
        fixture.until(game, lambda current: current.state.phase == "postcombat_main"
                      and current.state.pending_decision is not None
                      and current.state.pending_decision.kind == "priority")
        active = game.state.active_player
        turn = game.state.turn_sequence
        for _ in range(2):
            game.engine.turn_steps.schedule_additional_beginning(active, source="fixture-phase-grant")
        game.engine.schedule_delayed_trigger(
            controller=active, label="Extra upkeep", event_kind="step.begin", once=False,
            condition={"phase": "beginning", "step": "upkeep", "player": active},
            stack_template={"label": "Extra upkeep", "context": {"dynamic_effects": [{"op": "draw", "player": active, "count": 1, "private": True}]}})
        fixture.checkpoint(game)
        refs = set()
        for _ in range(2):
            fixture.until(game, lambda current: any(item.label == "Extra upkeep" and item.ref not in refs
                                                    for item in current.state.stack))
            item, = [item for item in game.state.stack if item.label == "Extra upkeep"]
            refs.add(item.ref)
            self.assertEqual(turn, game.state.turn_sequence)
            game = fixture.replay(game, load=True)
        self.assertEqual(2, len(refs))
