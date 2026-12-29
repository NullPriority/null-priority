"""Detached engine combat and mana queries used by the projected-state planner."""
from collections import Counter
from copy import deepcopy
from random import getstate
from unittest import TestCase
from unittest.mock import patch

from quorune.local_ai_budget import resources
from quorune.local_ai_exchange import Unit, intercept
from quorune.local_ai_preview import payable, projected_exchange
from quorune.local_ai_next import NextPilot
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue
from test_local_ai_objectives import projected


def body(ref, p, q, *keys, **kwargs):
    return Unit.read(creature(ref, p, q, k=list(keys), **kwargs))


class EnginePreviewTests(TestCase):
    def test_known_top_cast_is_usable_only_for_the_current_private_grant(self):
        packet = position()
        hero = packet["state"]["players"]["A"]
        hero.update(life=20, mana={"U": 1}, bf=[{
            "id": "engine", "t": "Enchantment",
            "forecast": {"trigger": {"own_cast": True, "cast_types": ["artifact"]}},
            "effects": {"trigger": {"draw": 1}},
        }])
        hero["known_top"] = [{"id": "upper", "t": "Artifact", "mv": 1, "m": "{U}"},
                             {"id": "future", "t": "Creature"}]
        rival = packet["state"]["players"]["B"]
        rival["known_top"] = [{"id": "unrelated", "t": "Instant"}]
        packet["state"]["turn"].update(phase="precombat_main", step="main")
        offered = {**issue("upper", price={"U": 1}), "from": "library"}
        request = decision("priority", ["pass", offered])
        pilot = NextPilot()
        board = pilot.history.read(packet, request, True)
        self.assertEqual("library", board.cards["upper"]["zone"])
        self.assertEqual([], board.hand)
        self.assertNotIn("future", board.cards)
        self.assertNotIn("unrelated", board.cards)
        self.assertEqual("upper", choose(pilot, packet, request).action_id)
        self.assertNotIn("upper", pilot.history.read(packet, decision("priority", ["pass"]), True).cards)
        packet["principal"] = "pilot:B"
        self.assertNotIn("upper", pilot.history.read(packet, request, True).cards)
        packet["principal"] = "pilot:A"
        hero["known_top"][0]["fd"] = True
        self.assertNotIn("upper", pilot.history.read(packet, request, True).cards)
        for top in ([], [{"id": "upper", "fd": True}]):
            hero["known_top"] = top
            reply = choose(NextPilot(), packet, request)
            self.assertIn(reply.action_id, {"pass", "upper"})
            self.assertFalse(reply.automatic_fallback)

    def test_keyword_and_land_evasion_use_actual_engine(self):
        shadow = body("s", 2, 2, "Shadow")
        green = body("g", 2, 5, colors=["G"])
        scary = body("a", 4, 2, "Fear")
        self.assertFalse(intercept(green, scary))
        self.assertTrue(intercept(body("b", 2, 3, colors=["B"]), scary))
        self.assertTrue(intercept(body("ar", 1, 2, t="Artifact Creature"), scary))
        self.assertFalse(intercept(shadow, green))
        self.assertFalse(intercept(green, shadow))
        self.assertTrue(intercept(body("b", 1, 1, "Reach"), body("fly", 2, 2, "Flying")))
        self.assertFalse(intercept(green, body("fire", 3, 3, "Intimidate", colors=["R"])))
        view = position()
        player = view["state"]["players"]["A"]
        player["bf"].append(dict(id="l", t="Basic Land \u2014 Island"))
        guard = Unit.read(player["bf"][0], projected(view))
        self.assertFalse(intercept(guard, body("i", 1, 1, "Islandwalk")))
        self.assertTrue(intercept(guard, body("f", 1, 1, "Forestwalk")))

    def test_snapshot_trample_honors_prior_damage_and_simultaneous_lifelink(self):
        attacker = body("attacker", 6, 4, "Trample", "Lifelink")
        guard = body("guard", 4, 5, "Lifelink", dmg=2)
        actual = projected_exchange(attacker, [guard])
        self.assertEqual((3, 6, 4, {"guard"}), (actual.damage, actual.gain, actual.healed, actual.casualties))
        self.assertGreater(actual.lost, 0)
        self.assertGreater(actual.killed, 0)

    def test_first_strike_deaths_and_trample_when_no_blockers_remain(self):
        normal = body("unit", 3, 1, "Double strike")
        guard = body("guard", 8, 2)
        self.assertEqual(0, projected_exchange(normal, [guard]).damage)
        trample = body("unit", 3, 1, "Double strike", "Trample")
        self.assertEqual(4, projected_exchange(trample, [guard]).damage)
        early = projected_exchange(body("unit", 3, 2), [body("block", 1, 5, "First strike", "Deathtouch")])
        self.assertGreater(early.lost, 0)
        self.assertEqual(0, early.killed)
        self.assertEqual(3, projected_exchange(body("t", 5, 3, "Trample", "Deathtouch"),
                                              [body("x", 1, 7), body("y", 1, 8)]).damage)

    def test_preview_does_not_need_a_live_game_or_read_rival_concealed_cards(self):
        view = position()
        hero = view["state"]["players"]["A"]
        hero["bf"] = [dict(id="blue", t="Land", produced_mana=["U"]),
                      dict(id="either", t="Land", produced_mana=["B", "U"])]
        before = deepcopy(view)
        random_state = getstate()
        for secret in ("hiddenA", "hiddenB"):
            other = deepcopy(view)
            other["state"]["players"]["B"]["hand"] = [creature(secret, 98, 98)]
            board = projected(other)
            self.assertNotIn(secret, board.cards)
            funds = resources(board)
            self.assertTrue(payable(funds, Counter(U=1, B=1), set()))
            self.assertFalse(payable(funds, Counter(B=2), set()))
            self.assertFalse(payable(funds, Counter(U=1, B=1), {"either"}))
            self.assertIsNone(payable(funds, Counter(S=1), set()))
        self.assertEqual(view, before)
        self.assertEqual(random_state, getstate())

    def test_projection_releases_only_required_immutable_participant_facts(self):
        from quorune.combat_damage_assignment import build_combat_damage_assignment_proposal as build
        from quorune.combat_damage_snapshot import CombatDamageSnapshot
        with patch("quorune.local_ai_preview.build_combat_damage_assignment_proposal", wraps=build) as query:
            projected_exchange(body("one", 5, 4, "Trample"), [body("two", 2, 3)])
        self.assertEqual(2, query.call_count)
        for request in query.call_args_list:
            self.assertEqual({"snapshot", "seat"}, request.kwargs.keys())
            snapshot = request.kwargs["snapshot"]
            self.assertIsInstance(snapshot, CombatDamageSnapshot)
            self.assertEqual(["one", "two"], [row.reference for row in snapshot.participants])
            self.assertFalse(hasattr(snapshot, "state") or hasattr(snapshot, "rng"))
