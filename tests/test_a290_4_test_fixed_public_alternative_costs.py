import unittest
import test_fixed_public_alternative_costs as fixtures
from quorune.model import TurnHistoryEvent
from quorune.public_alternative_costs import COMBAT_DAMAGE_HISTORY_MARKER, COMMANDER_DAMAGE_HISTORY_MARKER, FixedPublicAlternativeCondition, FixedPublicAlternativeConditionKind, fixed_public_alternative_condition_met


class FixedPublicAlternativeCostConditionTests(unittest.TestCase):
    host = staticmethod(fixtures.FixedPublicAlternativeCostConditionTests.host)
    assert_condition = fixtures.FixedPublicAlternativeCostConditionTests.assert_condition

    def test_player_combat_price_uses_original_damage_even_after_departure(self):
        kinds = FixedPublicAlternativeConditionKind
        for kind, source in (
            (kinds.FREERUNNING, "assassin"),
            (kinds.FREERUNNING, COMMANDER_DAMAGE_HISTORY_MARKER),
            (kinds.PROWL, "rogue"),
        ):
            condition = FixedPublicAlternativeCondition(kind=kind).to_dict()
            fields = dict(actor="A", target="D", amount=1, target_kind="player",
                          types=(COMBAT_DAMAGE_HISTORY_MARKER, "creature", source))
            for change, expected in (
                ({}, True),
                ({"target": "A"}, True),
                ({"target": "unknown"}, False),
                ({"target_kind": "permanent"}, False),
                ({"amount": 0}, False),
                ({"actor": "C"}, False),
                ({"types": ("creature", source)}, False),
                ({"types": (COMBAT_DAMAGE_HISTORY_MARKER, "creature")}, False),
                ({"types": (COMBAT_DAMAGE_HISTORY_MARKER, source)}, kind is kinds.PROWL),
            ):
                with self.subTest(kind=kind, source=source, change=change):
                    event = TurnHistoryEvent("player_damaged", **{**fields, **change})
                    host, card = self.host((event,))
                    host.active_seats = ("A", "B", "C")
                    self.assertEqual(expected, fixed_public_alternative_condition_met(
                        host, "A", card, condition,
                    ))
                    self.assertEqual((event,), host._current_turn_history("player_damaged"))
                    host._current_turn_history = lambda kind: ()
                    self.assertFalse(fixed_public_alternative_condition_met(host, "A", card, condition))

    def test_freerunning_cannot_join_distinct_damage_sources(self):
        self.assert_condition(FixedPublicAlternativeConditionKind.FREERUNNING, (
            TurnHistoryEvent("player_damaged", actor="A", target="B", amount=1,
                             types=(COMBAT_DAMAGE_HISTORY_MARKER, "creature")),
            TurnHistoryEvent("player_damaged", actor="A", target="C", amount=1,
                             types=("assassin", "creature")),
        ), expected=False)
