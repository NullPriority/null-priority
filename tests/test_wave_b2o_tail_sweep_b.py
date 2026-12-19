"""Focused Wave B2o tests covering Tail Sweep B CR invariants and hardenings."""
from __future__ import annotations

import unittest

from quorune.conditional_exile_model import (
    ConditionalExileBinding,
    conditional_departure_destinations,
)
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.day_night import _designation_after_casts
from quorune.errors import GameRuleError
from quorune.life_gain_permission import ALLOW_ALL_LIFE_GAIN, LifeGainPermissionSnapshot
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.prototype_model import PrototypeSpec
from quorune.rules.face_characteristic_values import printed_face_colors
from quorune.rules.graveyard_arrival_order import (
    GraveyardArrivalChoiceRequired,
    validate_prepared_graveyard_orders,
)
from quorune.rules.player_life_exchange import plan_life_redistribution
from quorune.rules.prototype import CopiablePrototype
from quorune.rules.random_selection import RandomMethodAgreement, resolve_coin


class _FakeCard:
    def __init__(self, oid: str, lid: str, ref: str, owner: str) -> None:
        self.object_id = oid
        self.logical_object_id = lid
        self.ref = ref
        self.owner = owner
        self.is_card_object = True


class _FakeMove:
    def __init__(self, oid: str, lid: str, origin: str, destination: str) -> None:
        self.object_id = oid
        self.logical_object_id = lid
        self.origin = origin
        self.destination = destination


class WaveB2oTailSweepBTests(unittest.TestCase):
    # CR 105.2
    def test_printed_face_colors_devoid_and_explicit_empty(self) -> None:
        self.assertEqual(
            printed_face_colors({"mana_cost": "{2}{R}", "keywords": ("devoid",)}),
            [],
        )
        self.assertEqual(
            printed_face_colors({"mana_cost": "{1}{U}", "keywords": frozenset({"Devoid"})}),
            [],
        )
        self.assertEqual(
            printed_face_colors({"mana_cost": "{2}{R}", "colors": [], "colors_explicit": True}),
            [],
        )
        # Legacy unmarked [] still derives colors from mana cost.
        self.assertEqual(
            printed_face_colors({"mana_cost": "{2}{R}", "colors": []}),
            ["R"],
        )
        with self.assertRaises(ValueError):
            printed_face_colors({"mana_cost": "{2}{R}", "colors": [], "colors_explicit": True}, fixed_spell=True)

    # CR 119.7 / 119.8
    def test_plan_life_redistribution_multi_seat_and_denial(self) -> None:
        lives = {"A": 40, "B": 30, "C": 20}
        changes = plan_life_redistribution(
            (("A", "B"), ("B", "C"), ("C", "A")), lives, ALLOW_ALL_LIFE_GAIN,
        )
        self.assertEqual([(c.player, c.amount) for c in changes], [("A", -10), ("B", -10), ("C", 20)])
        # Denying C's gain rejects the whole redistribution.
        deny_c = LifeGainPermissionSnapshot(denied_players=("C",))
        self.assertIsNone(
            plan_life_redistribution((("A", "B"), ("B", "C"), ("C", "A")), lives, deny_c)
        )
        # Denying A's loss rejects the whole redistribution (CR 119.8).
        deny_a_loss = LifeGainPermissionSnapshot(denied_loss_players=("A",))
        self.assertIsNone(
            plan_life_redistribution((("A", "B"), ("B", "C"), ("C", "A")), lives, deny_a_loss)
        )
        # Non-permutation rejected.
        self.assertIsNone(plan_life_redistribution((("A", "B"), ("B", "B")), lives, ALLOW_ALL_LIFE_GAIN))
        # Identity permutation is legal with empty delta list.
        self.assertEqual(plan_life_redistribution((("A", "A"),), lives, ALLOW_ALL_LIFE_GAIN), ())

    # CR 406.5
    def test_conditional_departure_destinations_validation_and_iterators(self) -> None:
        src1 = ContinuousObjectIdentity("src1", "lsrc1")
        src2 = ContinuousObjectIdentity("src2", "lsrc2")
        ex1 = ExiledObjectIdentity("c1", "ref1", "lc1")
        ex1_reexiled = ExiledObjectIdentity("c1", "ref1", "lc2")
        b1 = ConditionalExileBinding("b1", src1, (ex1,))
        b2 = ConditionalExileBinding("b2", src2, (ex1_reexiled,))

        # Generator inputs succeed and keep separate exile stays distinct.
        result = conditional_departure_destinations((b for b in (b1, b2)), (s for s in (src1, src2)))
        self.assertEqual(
            result,
            {("c1", "lc1"): "battlefield", ("c1", "lc2"): "battlefield"},
        )
        # Non-typed entries rejected cleanly.
        with self.assertRaises(ValueError):
            conditional_departure_destinations(("bad",), (src1,))
        with self.assertRaises(ValueError):
            conditional_departure_destinations((b1,), ("bad",))
        # Duplicate departure rejected.
        with self.assertRaises(ValueError):
            conditional_departure_destinations((b1,), (src1, src1))
        # Cross-source overlap on same exile stay rejected.
        b_overlap = ConditionalExileBinding("b3", src2, (ex1,))
        with self.assertRaises(ValueError):
            conditional_departure_destinations((b1, b_overlap), (src1, src2))

    # CR 705.1 / 705.2 / 705.3
    def test_random_method_agreement_and_coin_overrides(self) -> None:
        participants = ("A", "B")
        with self.assertRaises(ValueError):
            RandomMethodAgreement.unanimous(participants, {"A": True, "B": True}, ())
        with self.assertRaises(ValueError):
            RandomMethodAgreement.unanimous(participants, {"A": True, "B": False}, ("tails", "heads"))
        agreement = RandomMethodAgreement.unanimous(participants, {"A": True, "B": True}, ("tails", "heads"))

        # Face-only flip produces no winner or loser.
        face_only = resolve_coin(
            seed=1, instruction_key="k1", seat="A", participants=participants,
            call=None, agreement=agreement, sampler=lambda **_: True,
        )
        self.assertEqual(face_only.face, "heads")
        self.assertIsNone(face_only.winner)
        self.assertIsNone(face_only.loser)

        # Forced face overrides natural result when scoring a call.
        forced = resolve_coin(
            seed=1, instruction_key="k2", seat="A", participants=participants,
            call="heads", caller="A", forced_face="heads",
            agreement=agreement, sampler=lambda **_: False,
        )
        self.assertEqual(forced.natural, "tails")
        self.assertEqual(forced.face, "heads")
        self.assertEqual(forced.winner, "A")
        self.assertIsNone(forced.loser)

    # CR 719.3c / 719.3d
    def test_copiable_prototype_strict_decoding(self) -> None:
        spec = PrototypeSpec(mana_cost="{1}{G}", power=3, toughness=3)
        snap = CopiablePrototype(spec, True)
        self.assertEqual(CopiablePrototype.from_dict(snap.to_dict()), snap)
        with self.assertRaises(ValueError):
            CopiablePrototype.from_dict({"definition": spec.to_dict(), "selected": 1})

    # CR 732.2a / 732.2b
    def test_day_night_uses_max_individual_team_casts(self) -> None:
        # Two allies casting 1 each does NOT turn night into day (max == 1 < 2).
        self.assertEqual(
            _designation_after_casts(
                "night",
                previous_active_player="A",
                previous_active_players=("A", "B"),
                cast_counts={"A": 1, "B": 1},
            ),
            "night",
        )
        # Single ally casting 2 turns night into day.
        self.assertEqual(
            _designation_after_casts(
                "night",
                previous_active_player="A",
                previous_active_players=("A", "B"),
                cast_counts={"A": 0, "B": 2},
            ),
            "day",
        )
        # Zero casts across coalition excludes opposing archenemy's casts.
        self.assertEqual(
            _designation_after_casts(
                "day",
                previous_active_player="A",
                previous_active_players=("A", "B"),
                cast_counts={"A": 0, "B": 0, "E": 3},
            ),
            "night",
        )

    # CR 404.3
    def test_graveyard_arrival_order_requires_owner_choice(self) -> None:
        cards = {
            "c1": _FakeCard("c1", "l1", "r1", "A"),
            "c2": _FakeCard("c2", "l2", "r2", "A"),
        }
        prepared = {
            "c1": _FakeMove("c1", "l1", "battlefield", "graveyard"),
            "c2": _FakeMove("c2", "l2", "hand", "graveyard"),
        }
        with self.assertRaises(GraveyardArrivalChoiceRequired):
            validate_prepared_graveyard_orders(None, prepared=prepared, cards=cards, apnap_order=("A", "B"))
        with self.assertRaises(GameRuleError):
            validate_prepared_graveyard_orders("invalid", prepared=prepared, cards=cards, apnap_order=("A", "B"))


if __name__ == "__main__":
    unittest.main()
