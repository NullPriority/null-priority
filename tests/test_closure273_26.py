import unittest
from dataclasses import replace
from types import SimpleNamespace

from quorune.engine import CommanderEngine
from quorune.convoke import ConvokePaymentPlan, _mana_vector
from quorune.casting_payment_keywords import CastingPaymentKeywordError
from quorune.rules.casting.costs import _apply_delve, revalidate_delve_payment
from quorune.rules.casting.face_queries import (
    current_printed_cast_mana_cost, offered_cast_methods, prospective_cast_card,
)
from quorune.rules.casting.model import CastProposalError
from test_nonmodal_face_mana_value import face_record, face_card


class CastingBoundaryTests(unittest.TestCase):
    def test_copy_face_cannot_drift_or_disappear(self):
        card = face_card(zone="outside", object_kind="card_copy", active_face=None)
        for layout in ("split", "adventure", "modal_dfc"):
            record = face_record(layout=layout)
            host = SimpleNamespace(card_record=lambda _: record,
                                   _select_cast_face=lambda r, n: CommanderEngine._select_cast_face(None, r, n))
            view = prospective_cast_card(host, card, "Back")
            self.assertEqual(((None, "Back"),), offered_cast_methods(host, view))
            self.assertEqual("", current_printed_cast_mana_cost(host, view, record))
            with self.assertRaises(CastProposalError):
                prospective_cast_card(host, view, "Front")
            for changed in (None, "Front"):
                with self.assertRaises(CastProposalError):
                    current_printed_cast_mana_cost(host, replace(view, active_face=changed), record)
            self.assertIsNone(card.active_face)

    def test_delve_before_mixed_taps(self):
        card = face_card(zone="graveyard", active_face=None)
        host = SimpleNamespace(state=SimpleNamespace(cards={card.object_id: card}, players={
            "B": SimpleNamespace(zones={"graveyard": [card.object_id]})}))
        option = {"requirements": {"GENERIC": 2, "U": 1}}

        def select(refs):
            return _apply_delve(host, "B", option, {"delve_cards": refs}, hint=False,
                                spend_context=None, followed_by_tap_payment=True, choice_schema={})

        for invalid in (False, "", {}, [card.ref, card.ref]):
            self.assertFalse(select(invalid))
        self.assertTrue(select([card.ref]))
        self.assertEqual(1, option["requirements"]["GENERIC"])
        vector = _mana_vector({"U": 1})
        option.update(requirements={"U": 1}, convoke_payment=ConvokePaymentPlan(vector, vector).to_dict(),
                      mixed_tap_payment={"schema_version": 1, "improvise_cards": ["rock"]},
                      selected_tap_cost_cards=["rock"])
        self.assertEqual((card.ref,), revalidate_delve_payment(host, "B", option).selected_refs)
        for refs in ([], ["other"], ["rock", "rock"]):
            option["mixed_tap_payment"]["improvise_cards"] = refs
            with self.assertRaises(CastingPaymentKeywordError):
                revalidate_delve_payment(host, "B", option)
