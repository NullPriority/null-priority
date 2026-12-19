from types import SimpleNamespace as NS
import unittest

from quorune.counter_permission import (CounterPermissionSnapshot, CounterProhibitionRule,
                                        FixedCounterProhibitionSpec)
from quorune.counter_state import (CounterChange, commit_counter_changes, plan_counter_changes,
                                    player_counter_snapshot)
from quorune.errors import GameRuleError
from quorune.rules.team_combat import TeamCombat
from quorune.semantic_choices.demonstrate import prepare_demonstrate, complete_demonstrate
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.team import TeamLedger


class TeamRelations(unittest.TestCase):
    def setUp(self):
        order = tuple("CDAB")
        config = NS(format_name="two_headed_giant", giant_teams=dict(zip("ABCD", "xyxy")))
        self.state = NS(config=config, players={s: NS(in_game=True, life=30, energy=0,
                        poison=0, counters={}) for s in order}, active_player="A", turn_order=order)
        self.host = NS(state=self.state, active_seats=order)
        self.ledger = TeamLedger.read(self.state)

    def test_repair275_opponents_TeamRelations_copy(self):
        from tests.test_demonstrate import DemonstrateChoiceTests
        effect, context, query = DemonstrateChoiceTests().fixture()
        query.team_groups = self.ledger.opposition_groups(query.seats)
        query.active_seats = tuple("ADCB")
        first = prepare_demonstrate(effect, context)
        cont = NS(effect=first.continuation_effect, stack_ref=context.stack_ref)
        _, next_effect = complete_demonstrate(cont, {"choice": "copy"}, query).prepend_effects
        second = prepare_demonstrate(next_effect, context)
        self.assertEqual(["D", "B"], second.request.choice.choice_schema()["legal_values"])
        cont.effect = second.continuation_effect
        query.active_seats = tuple("ABC")
        for seat in "CD":
            with self.assertRaises(SemanticChoiceError):
                complete_demonstrate(cont, {"choice": seat}, query)
        result = complete_demonstrate(cont, {"choice": "B"}, query)
        self.assertEqual("B", result.prepend_effects[0]["player"])
        query.active_seats = tuple("AC")
        self.assertIsNotNone(prepare_demonstrate(next_effect, context).auto_continue)

    def test_repair275_opponents_TeamRelations_sides(self):
        order = self.state.turn_order
        self.assertEqual(("A",), TeamLedger().your_team("A", order))
        self.assertEqual(("C", "A"), TeamCombat.turn_members(self.state, "A"))
        sides = TeamCombat.read(self.host)
        self.assertEqual(("C", "A"), sides.attacking)
        self.assertEqual(("D", "B"), sides.defense("B"))
        self.assertEqual(sides, TeamCombat.restore(sides.snapshot(), GameRuleError))
        self.host.active_seats = tuple("ACDX")
        with self.assertRaises(GameRuleError):
            TeamCombat.read(self.host)

    def test_pairs(self):
        self.assertEqual(15, self.ledger.poison_threshold(self.state.config))
        for labels in ("xxxy", "xxyyzz", "xxxyyy"):
            teams = dict(zip("ABCDEF", labels))
            self.state.config.giant_teams = teams
            with self.assertRaises(ValueError):
                TeamLedger.from_config(self.state.config, teams)

    def test_counters(self):
        def update(*changes):
            return commit_counter_changes(self.host, plan_counter_changes(self.host, changes))

        steps = update(*(CounterChange("player", s, "poison", 1) for s in "AC"))
        self.assertEqual([("A", 1), ("C", 2)], [(s.subject_id, s.after) for s in steps])
        update(CounterChange("player", "A", "energy", 3),
               CounterChange("player", "C", "poison", -1))
        self.assertEqual({"energy": 3, "poison": 1}, player_counter_snapshot(self.state.players["A"]))
        self.assertEqual({"poison": 1}, player_counter_snapshot(self.state.players["C"]))
        self.assertEqual(1, self.ledger.poison_total(self.state, ("A", "C")))
        self.assertEqual(0, self.ledger.poison_total(self.state, ("B", "D")))
        self.state.players["C"].poison = 2
        with self.assertRaises(ValueError):
            self.ledger.value(self.state, "A", "poison")
        self.assertEqual(1, self.state.players["A"].poison)

    def test_permissions(self):
        def permissions(relation):
            spec = FixedCounterProhibitionSpec("player", relation, "poison")
            return CounterPermissionSnapshot((CounterProhibitionRule(spec, "source", "A"),))

        event = NS(kind="counter.place", affected_player="C",
                   payload={"target_kind": "player", "counter_name": "poison"})
        own = permissions("you")
        self.assertEqual("any", self.ledger.poison_permissions(event, own).rules[0].spec.relation)
        alliance = TeamLedger(alliances=self.ledger.pairs)
        self.assertEqual(own, alliance.poison_permissions(event, own))
        opponents = permissions("opponent")
        self.assertFalse(alliance.poison_permissions(event, opponents).rules)
        event.affected_player = "D"
        self.assertEqual(opponents, alliance.poison_permissions(event, opponents))
        self.assertFalse(self.ledger.poison_permissions(event, own).rules)

    def test_repair275_opponents_TeamRelations_life(self):
        from quorune.commander import StartingLife
        from quorune.effect_runtime.life_total_setting import (
            LifeRecipientRequired, LifeRecipientSelection, _recipients)
        from quorune.life_total_setting_model import LifeTotalValueSpec
        self.state.config.archenemy_seat = self.state.config.vanguard_modifiers = None
        initial = StartingLife.resolve(self.state.config, self.state.turn_order)
        self.assertEqual((("A", 30), ("B", 30)), initial.totals)
        self.state.revision = self.state.event_sequence = 1
        args = (self.host, self.ledger, ("C", "A"), {"C": 30, "A": 30}, "B",
                None, LifeTotalValueSpec("fixed", 10))
        with self.assertRaises(LifeRecipientRequired) as pause:
            _recipients(*args)
        prompt = pause.exception.prompt
        self.host.private_life_recipients = (LifeRecipientSelection(prompt, "A", "C"),)
        self.assertEqual(("C",), _recipients(*args))
        self.assertEqual(("C",), _recipients(*args))
        self.host.private_life_recipients = (LifeRecipientSelection(prompt, "D", "C"),)
        with self.assertRaises(GameRuleError):
            _recipients(*args)
