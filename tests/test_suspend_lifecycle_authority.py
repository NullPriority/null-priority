"""CR 702.62b lifecycle selection must agree across casting and upkeep."""

from unittest.mock import patch
import unittest

import test_suspend_rules as fixtures
from quorune.compiled_cast_lifecycles import (
    FixedCastLifecycleKind,
    compiled_fixed_cast_lifecycle_spec,
    compiled_fixed_cast_lifecycle_specs,
)
from quorune.record import authoritative_state_hash
from quorune.suspend import (
    build_suspend_offer,
    record_cast_suspension,
    suspend_upkeep_trigger_items,
)


class SuspendLifecycleAuthority(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.SuspendRuntimeTests.setUpClass()
        cls.addClassCleanup(fixtures.SuspendRuntimeTests.tearDownClass)

    def test_ambiguous_and_missing_declarations_deny_both_hand_and_exile(self):
        fixture = fixtures.SuspendRuntimeTests()
        game = fixture.session(70262092)
        engine = game.engine
        name = "Suspend Creature Fixture"
        hand = fixture.add_card(game, name=name, ref="AUTH-HAND")
        exile = fixture.add_card(game, name=name, ref="AUTH-EXILE", zone="exile")
        exile.counters["time"] = 1
        engine.state.players["A"].mana_pool["U"] = 1
        fixture.prepare_priority(game)
        declaration, = compiled_fixed_cast_lifecycle_specs(engine, hand)
        self.assertEqual(FixedCastLifecycleKind.SUSPEND, declaration.kind)
        for count in (0, 2, 1):
            with self.subTest(count=count), patch(
                "quorune.compiled_cast_lifecycles.compiled_fixed_cast_lifecycle_specs",
                return_value=(declaration,) * count,
            ):
                before = authoritative_state_hash(engine.state)
                selected = compiled_fixed_cast_lifecycle_spec(engine, hand, FixedCastLifecycleKind.SUSPEND)
                self.assertIs(declaration if count == 1 else None, selected)
                self.assertEqual(count == 1, build_suspend_offer(engine, "A", hand) is not None)
                items = suspend_upkeep_trigger_items(engine, active_player="A")
                self.assertEqual([exile.object_id] if count == 1 else [], [i.source_object_id for i in items])
                if count != 1:
                    self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_exile_grant_is_bound_to_the_current_incarnation_and_still_needs_time(self):
        fixture = fixtures.SuspendRuntimeTests()
        game = fixture.session(70262093)
        engine = game.engine
        card = next(c for c in engine.state.cards.values()
                    if c.owner == "A" and c.zone == "library" and c.object_kind == "card"
                    and not compiled_fixed_cast_lifecycle_specs(engine, c))
        engine.move_card(card.object_id, "exile", log=False)
        card.counters["time"] = 1
        self.assertEqual((), suspend_upkeep_trigger_items(engine, active_player="A"))
        card.counters.clear()
        record_cast_suspension(engine, card)
        self.assertEqual((), suspend_upkeep_trigger_items(engine, active_player="A"))
        card.counters["time"] = 1
        item, = suspend_upkeep_trigger_items(engine, active_player="A")
        self.assertEqual(card.object_id, item.source_object_id)
        self.assertTrue(item.context["suspend_spec"]["grants_suspend"])
        engine.move_card(card.object_id, "hand", log=False)
        engine.move_card(card.object_id, "exile", log=False)
        card.counters["time"] = 1
        self.assertNotEqual(card.logical_object_id, item.context["source_logical_object_id"])
        self.assertEqual((), suspend_upkeep_trigger_items(engine, active_player="A"))
