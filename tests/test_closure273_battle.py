from types import SimpleNamespace as NS
from unittest import TestCase

from quorune.entry_counters import battle_protector_plan, prospective_battle_entry_protector
from quorune.errors import GameRuleError
from quorune.selection.public_choice import PublicChoiceOwnerMixin


class SiegeTeams(TestCase):
    def setUp(self):
        self.state = NS(players=dict.fromkeys("ABCD"), config=NS(
            format_name="two_headed_giant", giant_teams=dict(zip("ABCD", "1122")),
        ))

    def test_entry_and_attacked_repair(self):
        args = dict(controller="A", active_seats=tuple("ABCD"), state=self.state)
        entry = dict(destination="battlefield", entry_characteristics={"type_line": "Battle — Siege"},
                     error_type=GameRuleError, **args)
        for seat in "AB":
            with self.assertRaises(GameRuleError):
                prospective_battle_entry_protector(**entry, supplied_protector=seat)
        self.assertEqual("D", prospective_battle_entry_protector(**entry, supplied_protector="D"))
        repair = dict(card_types=("battle",), subtypes=("siege",), entry=False,
                      protector="B", attacked=True, **args)
        self.assertEqual(("C", "D"), battle_protector_plan(**repair).candidates)
        repair["active_seats"] = ("A", "B")
        self.assertEqual("graveyard", battle_protector_plan(**repair).action)
        repair["protector"] = "D"
        self.assertEqual("skip", battle_protector_plan(**repair).action)

    def test_stale_repair_choice(self):
        battle = NS(ref="ref", logical_object_id="id", controller="A", zone="battlefield",
                    battle_protector="A", phased_out=False)
        self.state.cards = {"obj": battle}
        self.state.combat = NS(attackers={})
        host = PublicChoiceOwnerMixin()
        host.state = self.state
        host.active_seats = tuple("ABCD")
        host._effective_type_parts = lambda card: ({"battle"}, {"siege"}, ())
        offered = host._battle_protector_plan(battle, entry=False).candidates
        self.assertEqual(("C", "D"), offered)
        host._legacy_battle_choice = lambda *a, **kw: None
        host._decode_public_choice = lambda *a, **kw: NS(source_ref="ref", payload={
            "object_id": "obj", "logical_object_id": "id", "candidates": offered,
        })
        decision = NS(actors=("A",), responses={"A": {"protector": "C"}})
        self.state.config.giant_teams = dict(zip("ABCD", "1212"))
        with self.assertRaisesRegex(GameRuleError, "candidates changed"):
            host._complete_battle_protector_choice(decision)
        self.assertEqual("A", battle.battle_protector)

    def test_archenemy_allies_are_not_opponents(self):
        self.state.config = NS(format_name="archenemy", archenemy_seat="D")
        plan = battle_protector_plan(
            card_types=("battle",), subtypes=("siege",), controller="A", protector=None,
            active_seats=tuple("ABCD"), state=self.state, entry=True,
        )
        self.assertEqual(("D",), plan.candidates)
