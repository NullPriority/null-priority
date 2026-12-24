import unittest
from types import SimpleNamespace as Row
from unittest.mock import patch

from quorune.attachments import AttachmentRelationError
from quorune.conditional_exile_model import ConditionalExileBinding
from quorune.conditional_exile_return import decode_conditional_return
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.model import CardInstance
from quorune.replacement.model import ReplacementEffectError
from quorune.zone_transitions import ZoneTransitionOwner


class ZoneRepairTests(unittest.TestCase):
    def test_single_preflight(self):
        card = CardInstance("body", "BODY", "fixture", "Body", "A", "A", "battlefield")
        owner = ZoneTransitionOwner(Row(state=Row(cards={"body": card}, players={}, stack=[],
                                                  battlefield_entry_player_version=None),
                                        active_seats=("A", "B")))
        card.attachments.append("missing")
        with patch.object(owner, "_prepare_move", return_value=card) as prepare:
            with self.assertRaises(AttachmentRelationError):
                owner.move_card("body", "graveyard")
            prepare.assert_not_called()
            self.assertEqual(card.attachments, ["missing"])
            card.attachments.clear()
            self.assertIs(owner.move_card("body", "graveyard"), card)
            prepare.assert_called_once()

    def test_battlefield_return_replay(self):
        source = ContinuousObjectIdentity("source", "source@0")
        held = ExiledObjectIdentity("held", "HELD", "held@1")
        binding = ConditionalExileBinding("until:1", source, (held,))
        value = dict(conditional_bindings=[binding.to_dict()], conditional_departures=[source.to_dict()],
                     conditional_aura_targets={}, completed_choice=None, replacement_selections=[])

        def event(oid="held", logical="held@1"):
            return Row(kind="zone.change", affected_object=Row(object_id=oid),
                       payload=dict(origin="exile", destination="battlefield", logical_object_id=logical))

        for events in ((), (event("other"),), (event(logical="held@3"),), (event(), event())):
            with self.assertRaises(ReplacementEffectError):
                decode_conditional_return(Row, value, Row(events=events), ())
        restored = decode_conditional_return(Row, value, Row(events=(event(),)), ())
        self.assertEqual(restored.resume_kind, "conditional_return")
