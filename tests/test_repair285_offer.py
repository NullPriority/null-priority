from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.rules.casting import proposal as p
from quorune.cast_timing import SURCHARGE_FLASH_OPTION_FIELD


class Offer(TestCase):
    def test_repair285_offer_Offer_joint(self):
        request = p.CastProposalRequest.from_submission("A", {"card": "c"})
        source = NS(ref="c", logical_object_id="v")
        plan = (("targets", False), ("targets", True))
        seats = tuple("ABCD")
        begin = p.AnnouncementRole.begin
        with self.assertRaises(ValueError):
            begin(request, source, "k", seats[1:], set(plan))
        role = begin(request, source, "k", seats[1:], plan)
        for bad in (set(seats), dict.fromkeys(seats)):
            with self.assertRaises(ValueError):
                role.prompt("A", active=bad)
        role = role.answer("A", role.cursor, iter(seats), "opponent", "C")
        self.assertIsNone(role.prompt("C"))
        role = role.answer("A", role.cursor, seats, "targets", {"one": ["B"]})
        self.assertIsNone(role.prompt("D"))
        role = role.answer("C", role.cursor, seats, "targets", {"two": ["D"]})
        host = NS(pending_announcement=lambda *_: (role, "k"), active_seats=seats)
        bound = p.bind_announcement(host, request, source, p.CastProposalError)
        self.assertEqual({"one": ["B"], "two": ["D"]}, bound.response()["targets"])
        object.__setattr__(role.answers[0], "entries", (("one", None, None),))
        with self.assertRaises(p.CastProposalError):
            p.bind_announcement(host, request, source, p.CastProposalError)

    def test_repair285_offer_Offer_prices(self):
        plain = NS(to_dict=lambda: {"id": "normal"})
        aura = NS(to_dict=lambda: {"bestow_fingerprint": "a"})
        paid = NS(to_dict=lambda: {SURCHARGE_FLASH_OPTION_FIELD: {"generic": 1}})
        host = NS(state=NS(config=NS(strict_timing=True), active_player="B"))
        args = (host, "A", NS(zone="hand"), None, "Creature", (plain, aura, paid))
        with (patch("quorune.compiled_cast_timing.compiled_mana_surcharge_flash_spec"),
              patch("quorune.rules.casting.offering_costs.compiled_offering_spec", return_value=None),
              patch("quorune.rules.tap_creatures_flash_cost.compiled_tap_permanents_flash_spec",
                    return_value=None),
              patch.object(p, "compiled_sneak_timing_permissions", return_value=()),
              patch.object(p, "_combined_cast_timing_permissions", return_value=())):
            self.assertEqual((aura, paid), p._timed_prices(*args, skip=False))
            self.assertEqual(args[-1], p._timed_prices(*args, skip=True))

    def test_repair285_offer_Offer_graveyard(self):
        from tests.test_flashback_rules import FixedManaFlashbackRuntimeTests as Fixture
        from quorune.rules.temporary_cast_timing import TEMPORARY_CAST_TIMING_FIELD

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        fx = Fixture()
        session = fx.session(70234010)
        spell = fx.add_card(session, name="Dread Return", ref="DR")
        target = fx.add_card(session, name="Grizzly Bears", ref="GY")
        fuel = [fx.add_card(session, name="Grizzly Bears", ref=f"PAY{i}", zone="battlefield")
                for i in range(3)]
        fx.prepare_main(session)
        state = session.engine.state
        state.active_player = "A"
        with self.assertRaises(StopIteration):
            fx.cast_action(session.engine, spell)
        state.players["B"].stats[TEMPORARY_CAST_TIMING_FIELD] = {
            "schema_version": 1, "turn_sequence": state.turn_sequence, "scopes": ["sorcery_spells"]}
        state.pending_decision = None
        state.priority_player = None
        session.engine.permissions.invalidate_current()
        session.engine._grant_priority("B")
        session.engine.pump()
        action = fx.cast_action(session.engine, spell)
        option, = action["cost_options"]
        result = session.act("pilot:B", {"action_id": action["id"], "cost_option": option["id"],
                                        "targets": [target.ref], "pay": "auto",
                                        "sacrifice_cards": [card.ref for card in fuel]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("stack", state.cards[spell.object_id].zone)
