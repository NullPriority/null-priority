from dataclasses import dataclass
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

from quorune.counter_permission import CounterPermissionSnapshot, CounterProhibitionRule, FixedCounterProhibitionSpec
from quorune.counter_permission_events import apply_counter_permissions
from quorune.projection import StateProjector
from quorune.rules.live_modifier_quantities import CharacteristicQuantityScope, current_modifier_quantity
from quorune.semantic_choices import elected_nonland_exile as election
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.team import TeamLedger


@dataclass(frozen=True)
class Placement:
    affected_player: str
    payload: dict
    affected_object = None
    kind = "counter.place"
    applied_effects = ()


class TeamScopes(unittest.TestCase):
    def setUp(self):
        config = NS(format_name="two_headed_giant", giant_teams=dict(zip("ABCD", "xyxy")))
        players = {s: NS(in_game=True, poison=n, zones={"hand": [s], "library": [s]})
                   for s, n in zip("ABCD", (4, 7, 4, 7))}
        self.state = NS(config=config, players=players)
        self.ledger = TeamLedger.read(self.state)

    def test_repair276_opponents_TeamScopes_order(self):
        self.state.config.giant_order = (("D", "B"), ("C", "A"))
        self.assertEqual((("C", "A"), ("D", "B")), TeamLedger.read(self.state).pairs)
        self.state.config.giant_order = (("D", "A"), ("C", "B"))
        with self.assertRaises(ValueError):
            TeamLedger.read(self.state)

    def test_repair276_opponents_TeamScopes_inspection(self):
        projector = NS(state=self.state, seat_for=StateProjector.seat_for, _hand_is_public=lambda s: False,
                       _card_visible=lambda *a: False, _zone=lambda ids, p, **kw: ids)
        self.state.cards = dict(zip("ABCD", "ABCD"))
        def inspect(p):
            return StateProjector._hand_summary(projector, "C", p, {"B"})
        self.assertEqual({"known_hand": ["C"]}, inspect("pilot:A"))
        self.assertEqual({}, inspect("pilot:B"))
        self.assertEqual({}, inspect("spectator"))
        self.state.players["A"].in_game = False
        self.assertEqual({}, inspect("pilot:A"))

    def test_nonzero_poison(self):
        quantity = NS(scope=CharacteristicQuantityScope.OPPONENT_POISON_COUNTERS)
        def amount():
            return current_modifier_quantity(NS(state=self.state), NS(controller="A"), quantity)
        self.assertEqual(7, amount())
        self.assertEqual(4, self.ledger.value(self.state, "C", "poison"))
        self.state.players["D"].poison = 6
        with self.assertRaises(ValueError):
            amount()

    def test_prohibition(self):
        spec = FixedCounterProhibitionSpec("player", "you", "poison")
        permissions = CounterPermissionSnapshot((CounterProhibitionRule(spec, "source", "A"),))
        for seat, name, expected in (("C", "poison", 0), ("D", "poison", 1), ("C", "energy", 1)):
            event = Placement(seat, dict(target_kind="player", counter_name=name, amount=1, requested_amount=1))
            result = apply_counter_permissions(event, permissions, ledger=self.ledger)
            self.assertEqual(expected, result.payload["amount"])
            self.assertEqual(1, event.payload["amount"])
            self.assertEqual(result, apply_counter_permissions(result))

    def test_election(self):
        query = NS(active_seats=tuple("ADCB"), team_groups=self.ledger.pairs)
        self.assertEqual(("D", "B"), election._live_opponents(query, "A"))
        cont = NS(effect={"instruction": {"player": "A"}}, semantic_frame=NS(controller="A"))
        with patch.object(election, "validate_nonland_election_offer", return_value=("elect", None, None, ())):
            with self.assertRaises(SemanticChoiceError):
                election.complete_nonland_election(cont, {"choice": "C"}, query)
            query.active_seats = tuple("ABC")
            with self.assertRaises(SemanticChoiceError):
                election.complete_nonland_election(cont, {"choice": "D"}, query)
        query.team_groups = (("A", "C"),)
        with self.assertRaises(SemanticChoiceError):
            election._live_opponents(query, "A")

    def test_repair276_opponents_TeamScopes_library(self):
        from quorune.rules.private_opponent_top_exile import library_top_changes
        host = NS(state=self.state, apnap_order=lambda: tuple("DCBA"))
        host.state.cards = {s: NS(object_id=s, owner=s, zone="library", is_card_object=True) for s in "DB"}
        self.assertEqual([("D", "exile"), ("B", "exile")], library_top_changes(host, "A"))
        self.assertEqual([], library_top_changes(host, "A", attacker="C"))
        self.assertEqual([("B", "exile")], library_top_changes(host, "A", attacker="B"))

    def test_clash(self):
        from common import load_assets, make_rules_fixture_session
        from quorune.errors import GameRuleError
        from quorune.record import authoritative_state_hash
        from quorune.semantic_choices.clash import resolve_clash
        from tests.test_clash import ClashTests
        import json
        assets = load_assets()
        self.addCleanup(assets[0].close)
        cache = {}

        def game():
            host = make_rules_fixture_session(
                *assets, players=4, seed=301, prepared_rules_by_players=cache,
            ).engine
            fixture = ClashTests()
            fixture.place(host, "B", "Arcane Signet")
            fixture.place(host, "D", "Seedborn Muse")
            return host

        from quorune.engine import CommanderEngine
        from quorune.model import GameState
        host = game()
        other = CommanderEngine(assets[0], GameState.from_dict(host.state.to_dict()), host.semantics)
        text = "Clash with an opponent."
        with patch("quorune.rules.clash.clash_opponents", side_effect=lambda h, a: ("B",) if a == "D" else ()):
            result = resolve_clash(host, text, "D", choose_opponent=lambda *_: "B",
                                   choose_bottom=lambda prompt: prompt.player == "D")
        self.assertEqual("D", result.winner)
        self.assertEqual((("B", False), ("D", True)), result.placements)
        record = json.loads(json.dumps(host.state.events[-1].details["replay"]))
        before = authoritative_state_hash(other.state)
        with self.assertRaises(GameRuleError):
            resolve_clash(other, text, "D", replay=dict(record, placements=[["B", 0], ["D", True]]))
        self.assertEqual(before, authoritative_state_hash(other.state))
        self.assertEqual(result, resolve_clash(other, text, "D", replay=record))
        self.assertEqual(authoritative_state_hash(host.state), authoritative_state_hash(other.state))
