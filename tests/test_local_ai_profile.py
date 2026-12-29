"""Private roster summaries are independent of card identity, order, other lists and policy state."""
from copy import deepcopy
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from quorune.local_ai_next import NextPilot
from quorune.local_ai_profile import compile_profile, profiled_enricher, starting_list
from quorune.local_ai_strategy import goals
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue, spell


def record(tag, kind, cost=1, *colors):
    return SimpleNamespace(oracle_id=tag, type_line=kind, mana_value=cost, keywords=[],
                           colors=colors, power="1" if "Creature" in kind else None, toughness="2")


def payoff():
    return SimpleNamespace(
        event="spell.cast", active_zone="battlefield", ability_id="trigger:1", handlers=[], target_schema={},
        effects=[{"op": "draw", "count": 1, "player": "$controller"}],
        event_condition={"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
        ]},
    )


class OwnRosterTests(TestCase):
    def setUp(self):
        self.obs = position()
        self.cards = {
            "private spell": record("p1", "Instant", 1, "U"),
            "private creature": record("p2", "Creature", 3, "G"),
            "basic": record("p3", "Basic Land", 0),
            "payoff commander": record("p4", "Legendary Creature", 3, "U"),
            "copy of spell": record("p5", "Instant", 1, "U"),
        }
        self.roster = {"main": [["private spell", 26], ["basic", 38], ["private creature", 35]],
                       "commanders": ["payoff commander"]}
        self.db = SimpleNamespace(lookup=lambda name, *, fuzzy: self.cards[name])
        self.registry = SimpleNamespace(programs_for_oracle=lambda oid: [payoff()] if oid == "p4" else [])

    def test_exact_same_roles_independent_of_printing_and_submitted_order(self):
        known = compile_profile(self.roster, self.db, self.registry)
        again = deepcopy(self.roster)
        again["main"][0][0] = "copy of spell"
        again["main"].reverse()
        self.assertEqual(known, compile_profile(again, self.db, self.registry))
        self.assertEqual(known["size"], 99)
        self.assertEqual(known["supply"]["land"], 38)
        self.assertGreater(known["links"]["instant"], .5)
        for secret in (*self.cards, "p1", "p4", "cid", "oracle_id"):
            self.assertNotIn(secret, json.dumps(known))

    def test_read_submitted_list_only_and_exclude_all_other_boards(self):
        deck = SimpleNamespace(entries=[
            SimpleNamespace(name=n, board=k, quantity=1) for n, k in (
                ("other", "sideboard"), ("leader", "commander"), ("z", "mainboard"), ("a", "mainboard"),
            )
        ], commanders=["leader"])
        self.assertEqual(starting_list(deck), {"commanders": ["leader"], "main": [("a", 1), ("z", 1)]})

    def test_scope_is_authenticated_principal_even_when_the_actor_is_delegated(self):
        read = Mock(side_effect=lambda s: self.roster if s == "A" else self.fail("Tried to read a different player"))
        enrich = profiled_enricher(self.db, self.registry, read)
        view = {**self.obs, "decision": {"actor": "B"}}
        enrich(view)
        read.assert_called_once_with("A")
        view["deck_profile"]["supply"]["land"] = -1
        new_view = deepcopy(self.obs)
        enrich(new_view)
        self.assertEqual(38, new_view["deck_profile"]["supply"]["land"])
        read.assert_called_once_with("A")
        pilot = NextPilot()
        board = pilot.history.read(view, {"actor": "B", "kind": "priority", "legal_actions": []}, True)
        self.assertFalse(board.profile)

    def test_no_roster_or_profile_for_observer_or_arbiter(self):
        read = Mock()
        enrich = profiled_enricher(self.db, self.registry, read)
        for who in ("spectator", "arbiter", "pilot:", "pilot:unknown"):
            view = {**self.obs, "principal": who}
            enrich(view)
            self.assertNotIn("deck_profile", view)
        read.assert_not_called()

    def test_switching_games_invalidates_cached_summary(self):
        read = Mock(return_value=self.roster)
        apply = profiled_enricher(self.db, self.registry, read)
        apply(self.obs)
        fresh = position()
        fresh["state"]["game"]["id"] = "second"
        read.return_value = None
        apply(fresh)
        self.assertNotIn("deck_profile", fresh)
        self.assertEqual(2, read.call_count)

    def test_profile_affects_a_tie_and_concedes_to_visible_lethal(self):
        self.obs["deck_profile"] = compile_profile(self.roster, self.db, self.registry)
        ally = self.obs["state"]["players"]["A"]
        ally["hand"] = [spell("generic", "{U}", 1, {"draw": 1}),
                        spell("fits", "{U}", 1, {"draw": 1}),
                        spell("finish", "{U}", 1, {"damage": 8})]
        ally["hand"][0]["t"] = "Sorcery"
        req = decision("priority", ["pass", issue("generic"), issue("fits")])
        pilot = NextPilot()
        self.assertEqual("fits", choose(pilot, self.obs, req).action_id)
        req = decision("priority", ["pass", issue("generic"), issue("fits"), issue("finish", ["C"])])
        self.assertEqual("finish", choose(pilot, self.obs, req).action_id)

    def test_expiring_intent_is_bound_to_game_private_hand_and_price(self):
        pilot = NextPilot()
        self.obs["state"]["players"]["A"]["hand"] = [creature("source", 2, 2, cid="8ca423f9")]
        req = decision("priority", ["pass"])
        pilot.history.read(self.obs, req, True)
        pilot.history.commitment = ("8ca423f9", 9)
        board = pilot.history.read(self.obs, req, True)
        self.assertEqual("8ca423f9", board.commitment)
        self.assertIs(goals(board), goals(board))
        self.assertEqual("pass", choose(pilot, self.obs, req).action_id)
        self.obs["state"]["turn"]["seq"] = 10
        self.assertIsNone(pilot.history.read(self.obs, req, True).commitment)
        pilot.history.commitment = ("8ca423f9", 11)
        self.obs["state"]["game"]["id"] = "other"
        self.assertIsNone(pilot.history.read(self.obs, req, True).commitment)
        self.assertIsNone(pilot.history.commitment)
