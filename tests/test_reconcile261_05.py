import unittest
from unittest.mock import patch

import test_phasing
from quorune.continuous_effect_state import (
    ContinuousOperation, Layer, ResolutionEffectSource, create_resolution_continuous_effect,
)
from quorune.phasing import plan_untap_phasing


class GrantedPhasingTests(unittest.TestCase):
    fixture = test_phasing.PhasingRuntimeTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    register_fixture_cards_on_add = True
    session = fixture.session
    add = fixture.add
    prepare = fixture.prepare
    checkpoint = fixture.checkpoint
    replay = fixture.replay
    assert_normal_admission = fixture.assert_normal_admission
    _stage_end_step = fixture._stage_end_step
    _pass_end_step = fixture._pass_end_step

    def test_granted_phasing_skip_and_expiry(self):
        session = self.session(702260501)
        engine = session.engine
        keeper = self.add(engine, "Breezekeeper")
        body = self.add(engine, "Generic Bound Body")
        expired = self.add(engine, "Generic Bound Body", ref="expired")
        removed = self.add(engine, "Generic Bound Body", ref="removed")
        other = self.add(engine, "Generic Bound Body", seat="B", ref="other")
        stasis = self.add(engine, "Stasis", seat="D")
        self.prepare(session, actor="D", active="D")
        source = ResolutionEffectSource("fixture:grant", keeper.object_id, keeper.logical_object_id, keeper.ref)

        def apply(targets, operation, expiry=None):
            self.assertIsNotNone(create_resolution_continuous_effect(
                engine, source=source, targets=targets, layer=Layer.ABILITY, sublayer="6",
                operations=(ContinuousOperation(operation, "Phasing"),),
                expires_on_next_turn_of=expiry,
            ))

        apply((expired,), "add_ability")
        apply((body, removed, other), "add_ability", "B")
        apply((removed,), "remove_ability", "B")
        plan = plan_untap_phasing(engine, "A")
        self.assertIsNone(plan.unsupported)
        self.assertEqual(plan, plan_untap_phasing(engine, "A"))
        self.assertEqual({keeper.object_id, body.object_id, expired.object_id},
                         {row.object.object_id for row in plan.transitions})
        self._stage_end_step(session, "D")
        self._pass_end_step(session, "A")
        self.assertFalse(any(session.state.cards[c.object_id].phased_out for c in (keeper, body, expired)))
        session = self.replay(session, load=True)
        session.engine.move_card(stasis.object_id, "graveyard")
        self._stage_end_step(session, "D")
        self._pass_end_step(session, "A")
        for card in (keeper, body, expired, removed, other):
            self.assertEqual(card in (keeper, body), session.state.cards[card.object_id].phased_out)
        self.replay(session, load=True)

    def test_unbacked_keyword_still_pauses(self):
        session = self.session(702260502)
        engine = session.engine
        body = self.add(engine, "Generic Bound Body")
        self.prepare(session, actor="A", active="A")
        read = engine._effective_card_data

        def inject(card, **options):
            data = read(card, **options)
            return dict(data, keywords=["Phasing"]) if card is body else data

        with patch.object(engine, "_effective_card_data", side_effect=inject):
            plan = plan_untap_phasing(engine, "A")
        self.assertEqual(body.object_id, plan.unsupported)
        self.assertEqual((), plan.transitions)
        self.assertFalse(body.phased_out)
