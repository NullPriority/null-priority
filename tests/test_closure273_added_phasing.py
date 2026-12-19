from unittest.mock import patch

import test_battlefield_departure_phase_hold as hold
from quorune.continuous_effect_model import (
    ContinuousEffect, ContinuousEffectOrigin, ContinuousObjectIdentity, ContinuousOperation, Layer,
)
from quorune.phasing import phase_in_permanents, phase_out_permanent, plan_untap_phasing


class PhaseConnections(hold.BattlefieldDeparturePhaseHoldTests):
    def test_independent_return_invalidates_hold(self):
        game, source, king, equipment, _, _ = self.world(6104273)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        engine = game.engine
        live = game.state.cards[king.object_id]
        attached = game.state.cards[equipment.object_id]
        root = ContinuousObjectIdentity(live.object_id, live.logical_object_id)
        child = ContinuousObjectIdentity(attached.object_id, attached.logical_object_id)
        stale = ContinuousObjectIdentity(live.object_id, live.logical_object_id + "-old")
        self.assertEqual((), phase_in_permanents(engine, (child, stale)))
        self.assertTrue(live.phased_out)
        self.assertEqual((live.ref,), phase_in_permanents(engine, (root, root)))
        self.assertFalse(live.tapped)
        self.assertFalse(attached.phased_out)
        self.assertIsNone(live.phasing_record)
        self.assertEqual(live.ref, phase_out_permanent(engine, root, actor="A", reason="second absence"))
        self.assertIsNone(live.phasing_record.battlefield_departure_hold)
        engine.move_card(source.object_id, "graveyard")
        self.assertTrue(live.phased_out)
        self.assertTrue(attached.phased_out)

    def test_static_grant_requires_applied_and_trusted_row(self):
        game, source, king, _, _, _ = self.world(70226273)
        engine = game.engine
        live = game.state.cards[king.object_id]
        grant = ContinuousEffect(
            effect_id="fixture:static", source_id=source.object_id, timestamp=1,
            layer=Layer.ABILITY, sublayer="6", origin=ContinuousEffectOrigin.STATIC_ABILITY,
            operations=(ContinuousOperation("add_ability", "Phasing"),),
        )
        read = engine._effective_card_data

        def effective(card, **options):
            data = read(card, **options)
            if card is live:
                return dict(data, keywords=["Phasing"], _display_effects=(grant,))
            return data

        with patch.object(engine, "_effective_card_data", side_effect=effective), patch.object(
            engine, "_battlefield_program_characteristic_effects", return_value=(),
        ) as catalog:
            self.assertEqual(live.object_id, plan_untap_phasing(engine, "A").unsupported)
            catalog.return_value = (grant,)
            plan = plan_untap_phasing(engine, "A")
            self.assertIsNone(plan.unsupported)
            self.assertIn(live.object_id, {row.object.object_id for row in plan.transitions if row.out})
            self.assertFalse(live.phased_out)
