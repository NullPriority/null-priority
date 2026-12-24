"""CR 117.1c. Distinguish special actions during an outstanding trigger."""

import json
import unittest

import test_fixed_zone_cast_lifecycles as fixture
from quorune.model import StackItem
from quorune.record import authoritative_state_hash



class SpecialActionWindowTests(unittest.TestCase):
    setUpClass = classmethod(fixture.FixedZoneCastLifecycleRuntimeTests.setUpClass.__func__)
    tearDownClass = classmethod(fixture.FixedZoneCastLifecycleRuntimeTests.tearDownClass.__func__)
    session = fixture.FixedZoneCastLifecycleRuntimeTests.session
    add_card = fixture.FixedZoneCastLifecycleRuntimeTests.add_card
    prepare_main = staticmethod(fixture.FixedZoneCastLifecycleRuntimeTests.prepare_main)

    def test_foretell_over_trigger_excludes_plot_and_land(self):
        session = self.session(2480704, players=3)
        engine = session.engine
        foretell = self.add_card(session, name="Foretell Lifecycle Fixture", ref="F1")
        plot = self.add_card(session, name="Plot Lifecycle Fixture", ref="P1")
        land = self.add_card(session, name="Island", ref="L1", register=False)
        engine.state.players["A"].mana_pool.update({"C": 4, "R": 1})
        self.prepare_main(session)

        def special_actions():
            return {row["card"]: row["id"] for row in engine._priority_action_hints("A")["actions"]
                    if row.get("action") in {"play_land", "stage_cast_lifecycle"}}

        self.assertTrue({foretell.ref, plot.ref, land.ref} <= special_actions().keys())
        engine.state.stack.append(StackItem(
            stack_id="window", ref="S-WINDOW", kind="triggered_ability",
            controller="A", label="Pending trigger",
        ))
        self.prepare_main(session)
        available = special_actions()
        self.assertNotIn(plot.ref, available)
        self.assertNotIn(land.ref, available)
        submission = {"action_id": available[foretell.ref], "pay": "auto"}
        before = authoritative_state_hash(engine.state)
        self.assertFalse(session.act("pilot:C", submission).ok)
        self.assertEqual(before, authoritative_state_hash(engine.state))
        result = session.act("pilot:A", submission)
        self.assertTrue(result.ok, result.summary)
        card = engine.state.cards[foretell.object_id]
        self.assertEqual(("exile", True), (card.zone, card.face_down))
        self.assertEqual(["S-WINDOW"], [item.ref for item in engine.state.stack])
        for seat in "BC":
            self.assertNotIn(card.printed_name, json.dumps(session.packet(f"pilot:{seat}", full=True)))
