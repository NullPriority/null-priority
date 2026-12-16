import json
import unittest

from quorune.rules.spell_cast_events import (
    SpellCastEvent,
    SpellCastEventError,
    controlled_cast_shortfall,
)
from quorune.selection.exile_cast import mana_value_of_cost


class CastShortfallTests(unittest.TestCase):
    def test_announced_x_payment_survives_event_round_trip(self):
        event = SpellCastEvent(
            schema_version=7, card_ref="card:1", object_id="o1",
            logical_object_id="logical:1", controller="A", origin="hand",
            stack_ref="stack:1", types=("sorcery",), owner="A",
            mana_value=mana_value_of_cost("{X}{X}{B}", x_value=3),
            active_player="A", caster_spell_number=1, kicked=False,
            has_x_cost=True, has_adventure=False, keywords=(), phase="precombat_main",
            targets=(), creature_target_controllers=(), mana_spent_total=4,
        )
        context = json.loads(json.dumps(event.to_context()))
        self.assertEqual(3, controlled_cast_shortfall(context, "A"))
        from quorune.rules.spell_cast_events import SHORTFALL_FIELD, recheck_shortfall

        bound = dict(context, event="spell.cast", event_context=context, **{SHORTFALL_FIELD: 3})
        self.assertTrue(recheck_shortfall(json.loads(json.dumps(bound)), "A"))
        self.assertFalse(recheck_shortfall(bound, "B"))
        self.assertFalse(recheck_shortfall(dict(bound, stack="another"), "A"))
        self.assertFalse(recheck_shortfall(dict(bound, **{SHORTFALL_FIELD: 2}), "A"))
        self.assertIsNone(controlled_cast_shortfall(context, "B"))
        for paid in (7, 8):
            self.assertIsNone(controlled_cast_shortfall(dict(context, mana_spent_total=paid), "A"))
        with self.assertRaises(SpellCastEventError):
            controlled_cast_shortfall(dict(context, mana_spent_total=True), "A")
