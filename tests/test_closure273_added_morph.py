import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.errors import GameRuleError
from quorune.morph import (
    compile_fixed_mana_face_down_method, face_down_characteristics,
    MORPH_FACE_DOWN_ANNOTATION, MORPH_METHOD_ANNOTATION,
    morph_face_down_annotation, validated_face_down_mask, MorphError,
)
from quorune.rules import morph_actions as actions


class MorphBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.spec = compile_fixed_mana_face_down_method("Disguise {1}{G}")
        self.card = NS(object_id="o1", oracle_id="oracle-1", owner="B", zone="battlefield", controller="B",
                       ref="P1", printed_name="Private", active_face="Private", object_kind="card",
                       is_token=False, logical_object_id="original", face_down=True, phased_out=False,
                       annotations={}, permanent_composition=None, zone_timestamp=3,
                       known_to=("B",), revealed_to=(), transform_count=0, shared_type_doors=None)
        self.events = []
        self.host = NS(
            state=NS(revision=1, face_down_characteristics_version=1, cards={"o1": self.card},
                     players={"B": NS(stats={})}),
            _check_priority=lambda seat: None, _resolve_object=lambda *a, **kw: self.card,
            _cost_is_affordable=lambda *a, **kw: True,
            _log=lambda *args: self.events.append(args), _pay_for_cost=self.pay,
        )

    def pay(self, *args, **kwargs):
        self.events.append("payment")
        self.card.logical_object_id = "blink"
        return NS(spent={}, activations=[])

    def commit(self, **fields):
        with patch.object(actions, "_eligible_spec", return_value=self.spec):
            actions.commit_turn_face_up(self.host, seat="B", response={
                "card": "P1", "method": "disguise", **fields,
            })

    def test_cost_before_payment_rejects_changed_incarnation(self):
        with self.assertRaisesRegex(GameRuleError, "changed during mana"):
            self.commit(cost="{0}")
        disclosure, payment = self.events
        self.assertEqual("payment", payment)
        self.assertEqual({"object": "P1", "cost": "{1}{G}"}, disclosure[3])
        self.assertNotIn("Private", str(disclosure))

    def test_fixed_x_and_stale_offer_fail_before_disclosure(self):
        for fields in ({"x": 0}, {"x_value": 3}, {"proposal_fingerprint": "stale"}):
            with self.assertRaises(GameRuleError):
                self.commit(**fields)
            self.assertEqual([], self.events)
        for method in ("Morph", "Disguise"):
            self.assertIsNone(compile_fixed_mana_face_down_method(method + " {X}{G}"))

    def test_mask_is_detached_and_method_bound(self):
        for method in ("morph", "disguise"):
            spec = compile_fixed_mana_face_down_method(method + " {G}")
            self.card.annotations = {
                MORPH_FACE_DOWN_ANNOTATION: face_down_characteristics(method),
                MORPH_METHOD_ANNOTATION: morph_face_down_annotation(spec),
            }
            mask = validated_face_down_mask(self.card)
            self.assertEqual(("", "", [], ["Creature"], 2, 2), tuple(mask[k] for k in
                ("name", "mana_cost", "subtypes", "card_types", "power", "toughness")))
            self.assertEqual(["Ward {2}"] if method == "disguise" else [], mask["abilities"])
            mask["abilities"].append("Private")
            self.assertNotIn("Private", str(validated_face_down_mask(self.card)))
            self.card.annotations[MORPH_FACE_DOWN_ANNOTATION]["name"] = "Private"
            with self.assertRaises(MorphError):
                validated_face_down_mask(self.card)
