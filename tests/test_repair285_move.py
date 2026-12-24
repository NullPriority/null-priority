from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from common import keep_all, load_assets, make_session
from quorune.attachments import AttachmentRelationError
from quorune.cast_lifecycles import (
    FIXED_CAST_LIFECYCLE_CONTEXT_FIELD, FIXED_CAST_LIFECYCLE_STACK_ANNOTATION,
    compile_fixed_cast_lifecycle,
)
from quorune.conditional_exile_model import ConditionalExileBinding
from quorune.conditional_exile_return import return_after_source_departures
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.rules import entry_cast_information as entry
from quorune.zone_transitions import ZoneTransitionOwner


class MoveTests(unittest.TestCase):
    def test_batch_rejects_broken_last_attachment_before_preparation(self):
        db, first, second = load_assets()
        self.addCleanup(db.close)
        session = make_session(db, first, second, players=2, seed=4007004)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = engine.state.priority_player = None
        cards = [next(c for c in engine.state.cards.values() if c.owner == "A" and c.printed_name == name)
                 for name in ("Sol Ring", "Sensei's Divining Top")]
        for card in cards:
            engine.move_card(card.object_id, "battlefield", controller="A", log=False)
        changes = tuple((c.object_id, "graveyard") for c in cards)
        cards[1].attachments.append(cards[0].object_id)
        before = engine.state.to_dict()
        with patch.object(ZoneTransitionOwner, "_prepare_simultaneous_zone_batch") as prepare:
            with self.assertRaises(AttachmentRelationError):
                ZoneTransitionOwner(engine).move_cards_simultaneously(changes, reason="broken relation")
            prepare.assert_not_called()
        self.assertEqual(before, engine.state.to_dict())
        cards[1].attachments.clear()
        moved = ZoneTransitionOwner(engine).move_cards_simultaneously(changes, reason="corrected relation")
        self.assertEqual([c.object_id for c in cards], [c.object_id for c in moved])

    def test_return_choice_requires_exact_ordered_exile_set(self):
        source = ContinuousObjectIdentity("src", "src@1")
        ids = tuple(ExiledObjectIdentity(k, k, k + "@1") for k in ("left", "right"))
        binding = ConditionalExileBinding("return", source, ids)
        cards = {i.object_id: NS(**i.to_dict(), zone="exile", owner="A", is_token=False,
                                 is_spell_copy=False) for i in ids}
        host = NS(state=NS(cards=cards), active_seats=("A", "B"))
        events = tuple(NS(affected_object=i, payload=dict(logical_object_id=i.logical_object_id,
                                                          destination="battlefield")) for i in ids)
        with patch.object(ZoneTransitionOwner, "move_cards_simultaneously", return_value=()) as move:
            for bad in ((), events[:1], events[::-1]):
                with self.assertRaisesRegex(GameRuleError, "movements changed"):
                    return_after_source_departures(host, (binding,), (source,), expected_events=bad)
            move.assert_not_called()
            return_after_source_departures(host, (binding,), (source,), expected_events=events)
            move.assert_called_once()
            cards["right"].logical_object_id = "right@2"
            with self.assertRaisesRegex(GameRuleError, "movements changed"):
                return_after_source_departures(host, (binding,), (source,), expected_events=events)
            move.assert_called_once()

    def test_escape_receipt_checks_physical_designation(self):
        line = "Escape—{5}{G}{G}, Exile four other cards from your graveyard."
        spec = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
        card = NS(zone="stack", object_id="card", logical_object_id="card@2", owner="A",
                  annotations={FIXED_CAST_LIFECYCLE_STACK_ANNOTATION: spec.to_dict()})
        item = NS(card_object_id="card", ref="S1", kind="spell", context={"cast_origin": "graveyard"})
        host = NS(state=NS(cards={"card": card}, stack=[item], turn_history=[], turn_sequence=1,
                           players={"A": None, "B": None}))
        event = NS(object_incarnation="card@2", actor="B", origin="graveyard")
        with patch.object(entry, "current_turn_history_events", return_value=(event,)):
            with self.assertRaisesRegex(ValueError, "designation"):
                entry.capture_stack_cast_receipt(host, card, include_escape=True)
            item.context[FIXED_CAST_LIFECYCLE_CONTEXT_FIELD] = spec.to_dict()
            receipt = entry.capture_stack_cast_receipt(host, card, include_escape=True)
            self.assertTrue(receipt.escaped)
            self.assertEqual("B", receipt.caster)
            host.state.stack.append(item)
            with self.assertRaises(ValueError):
                entry.capture_stack_cast_receipt(host, card, include_escape=True)

    def test_stack_controller_fallback_is_scoped_to_entry(self):
        owner = ZoneTransitionOwner(NS(state=NS(battlefield_entry_player_version=2)))
        card = NS(zone="stack", controller="B")
        self.assertEqual("B", owner._entry_controller(card, "battlefield", None, None))
        self.assertEqual("A", owner._entry_controller(card, "battlefield", "A", None))
        self.assertIsNone(owner._entry_controller(card, "hand", None, None))
        card.zone = "hand"
        self.assertEqual("A", owner._entry_controller(card, "battlefield", None, "A"))
        self.assertIsNone(owner._entry_controller(card, "battlefield", None, None))
