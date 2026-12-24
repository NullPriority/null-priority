"Regression checks for simultaneous departure and retained public information."
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.control_effects import ControlEffectError, end_player_stack_control_effects, gain_control_of_refs
from quorune.team import TeamLedger
from quorune.rules.variant_spec import VariantSpec, Variant, Attack
from quorune.rules.next_turn_attack_restrictions import apply_until_protected_turn_attack_restrictions


class Departure(TestCase):
    def test_stack_order(self):
        def item(ref, controller, card=None):
            return NS(ref=ref, controller=controller, card_object_id=card, context={})
        stack = [item("spell", "A", "x"), item("ability", "B"), item("live", "C")]
        state = NS(stack=stack, cards={"x": NS(owner="C")})
        seen = []
        host = NS(state=state, move_card=lambda oid, zone, **kw:
                  seen.append((oid, zone, [i.ref for i in stack])))
        with patch("quorune.rules.event_spell_copy.pin_event_spell_copy_departure") as pin:
            self.assertEqual(end_player_stack_control_effects(host, ("B", "A")), {"ability"})
            pin.assert_called_once()
        self.assertEqual(seen, [("x", "exile", ["spell", "live"])])

    def test_absent_recipient(self):
        host = NS(active_seats=("C",), state=NS(eliminated_players=["A"], players={"A": None, "C": None}))
        def grant(seat):
            return gain_control_of_refs(host, actor="C", controller=seat, object_refs=("x",),
                                        duration=None, source=None, reason="test")
        self.assertEqual(grant("A"), ())
        with self.assertRaises(ControlEffectError):
            grant("unknown")
        apply_until_protected_turn_attack_restrictions(host, source_id="s", protected_player="C",
                                                       accepting_players=("A",))
        with self.assertRaises(ValueError):
            apply_until_protected_turn_attack_restrictions(host, source_id="s", protected_player="C",
                                                           accepting_players=("unknown",))

    def test_repair274_depart_Departure_life(self):
        players = {s: NS(in_game=s != "B", life=12) for s in "ABCD"}
        state = NS(players=players, config=NS(format_name="archenemy_commander", archenemy_seat="A"))
        ledger = TeamLedger.read(state)
        for seat in ledger.members("C"):
            players[seat].life -= 3
        self.assertEqual(ledger.value(state, "B", "life"), 12)
        self.assertEqual(ledger.value(state, "D", "life"), 9)
        self.assertFalse(ledger.are_opponents("B", "D"))

    def test_options(self):
        seats = tuple("DCBA")
        spec = VariantSpec.resolve(Variant.ALTERNATING_TEAMS, seats, teams=tuple("xyxy"),
                                   attack=Attack.RIGHT, radius=1, deploy=True)
        state = NS(players=dict.fromkeys("ABCD"), config=NS(multiplayer=spec))
        self.assertEqual(TeamLedger.read(state).opposition_groups(seats), (("D", "B"), ("C", "A")))
        with self.assertRaises(ValueError):
            VariantSpec.resolve(Variant.ALTERNATING_TEAMS, seats, teams=tuple("xxyy"))
        state.config.format_name = "archenemy"
        state.config.archenemy_seat = "A"
        with self.assertRaises(ValueError):
            TeamLedger.read(state)
