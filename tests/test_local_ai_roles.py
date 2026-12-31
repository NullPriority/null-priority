"""Decisions change with recipients, public danger and real payment constraints."""
from copy import deepcopy
from unittest import TestCase

from common import DB_PATH, make_session
from quorune import CardDatabase
from quorune.local_ai import LocalPilot
from quorune.local_ai_next import NextPilot
from quorune.local_ai_profile import roles
from quorune.record_checkpoint import authoritative_state_hash
from scripts.local_ai_eval import offline
from scripts.local_ai_next_challenge import Table, cast, inputs
from server.codex_seat_config import CodexSeatConfig, LOCAL_AI_MODEL, local_ai_difficulty
from session_fixture_support import make_deck
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue, spell


TEAM = "modify_all_matching_permanents_until_end_of_turn"


def pilot(level):
    return NextPilot() if level == 5 else LocalPilot(difficulty=level)


def duel():
    packet = position()
    state = packet["state"]
    del state["players"]["C"]
    me, rival = (state["players"][s] for s in "AB")
    me.update(life=40, mana={"G": 2}, bf=[dict(id="land", t="Land")])
    rival.update(life=40, bf=[creature("attack", 6, 4)])
    state["turn"].update(active="B", phase="combat", step="declare_blockers")
    state["combat"] = {"atk": {"attack": "A"}, "blk": {}}
    return packet, state, me, rival


def guard(*keywords, creatures=False):
    return spell("response", "{1}{G}", 2, {TEAM: 0}, team=keywords,
                 team_types=("creature",) if creatures else ())


class ResponseTests(TestCase):
    def test_a_pending_counter_changes_the_need_for_a_second_answer(self):
        packet, state, me, _ = duel()
        me["hand"] = [guard("hexproof", "indestructible")]
        req = decision("priority", ["pass", issue("response")])
        kill = dict(id="break", ctl="B", targets=["land"], kind="spell",
                    effects={"spell:front": {"destroy": 0}})
        denial = dict(id="counter", ctl="A", targets=["break"], kind="spell",
                      effects={"spell:front": {"counter_stack": 0}})
        state["stack"] = [denial, kill]
        self.assertEqual("pass", choose(NextPilot(), packet, req).action_id)
        state["stack"].insert(0, {**denial, "ctl": "B", "id": "reply", "targets": ["counter"]})
        self.assertEqual("response", choose(NextPilot(), packet, req).action_id)

    def test_guard_activation_requires_a_real_beneficiary(self):
        packet, state, me, _ = duel()
        me["bf"].append(dict(id="source", t="Artifact", effects={"ability:protect": {TEAM: 0}},
                             forecast={"ability:protect": {"team": ("indestructible",)}}))
        req = decision("priority", ["pass", dict(id="protect", action="activate", source="source", ability="protect",
                                                  cost_summary={"tap": True})])
        self.assertEqual("pass", choose(NextPilot(), packet, req).action_id)
        state["stack"] = [dict(id="break", ctl="B", kind="spell", targets=["land"],
                               effects={"spell:front": {"destroy": 0}})]
        self.assertEqual("protect", choose(NextPilot(), packet, req).action_id)

    def test_hold_a_hybrid_pump_for_a_close_race_or_a_lethal_hit(self):
        packet, state, me, rival = duel()
        state["turn"]["active"] = "A"
        state["combat"]["atk"] = {"ally": "B"}
        me["bf"].append(creature("ally", 4, 4))
        me["hand"] = [spell("boost", "{G}", 1, {"grant_keyword_until_end_of_turn": 0,
                                                "modify_stats_until_end_of_turn": 2},
                            granted="hexproof", toughness=2)]
        request = decision("priority", ["pass", issue("boost", ["ally"])])
        self.assertEqual("pass", choose(NextPilot(), packet, request).action_id)
        rival.update(life=6)
        self.assertEqual("boost", choose(NextPilot(), packet, request).action_id)

    def test_only_the_controller_affected_by_the_visible_threat_needs_protection(self):
        packet, state, me, _ = duel()
        me["hand"] = [guard("hexproof", "indestructible")]
        request = decision("priority", ["pass", issue("response")])
        state["players"]["C"] = {"life": 40, "bf": [{"id": "theirs", "t": "Land"}]}
        danger = dict(id="effect", ctl="B", targets=["theirs"], kind="spell",
                      effects={"spell:front": {"destroy": 0}})
        state["stack"] = [danger]
        self.assertEqual("pass", choose(NextPilot(), packet, request).action_id)
        danger["targets"] = ["land"]
        self.assertEqual("response", choose(NextPilot(), packet, request).action_id)
        me["hand"] = [guard("indestructible", creatures=True)]
        self.assertEqual("pass", choose(NextPilot(), packet, request).action_id)

    def test_scope_and_type_must_match_the_actual_destruction(self):
        packet, state, me, _ = duel()
        me["bf"].append(creature("ally", 2, 2))
        request = decision("priority", ["pass", issue("response")])
        me["hand"] = [guard("indestructible", creatures=True)]
        area = dict(id="wipe", ctl="B", kind="spell", effects={"spell:front": {"destroy_all": 0}})
        state["stack"] = [area]
        for kind, actor, relation, expected in (
            ("land", "B", "any", "pass"), ("creature", "B", "any", "response"),
            ("creature", "A", "opponents", "pass"), ("creature", "A", "any", "response"),
        ):
            with self.subTest(kind=kind, actor=actor, relation=relation):
                area.update(ctl=actor, forecast={"spell:front": {"sweep_type": kind, "sweep_side": relation}})
                self.assertEqual(expected, choose(NextPilot(), packet, request).action_id)
        me["hand"] = [guard("hexproof")]
        self.assertEqual("pass", choose(NextPilot(), packet, request).action_id)

    def test_blocker_can_be_saved_but_a_safe_creature_needs_no_shield(self):
        packet, state, me, _ = duel()
        me["bf"].append(creature("guard", 2, 3))
        me["hand"] = [guard("indestructible")]
        req = decision("priority", ["pass", issue("response")])
        self.assertEqual("pass", choose(NextPilot(), packet, req).action_id)
        state["combat"]["blk"] = {"attack": ["guard"]}
        self.assertEqual("response", choose(NextPilot(), packet, req).action_id)
        me["bf"][-1]["q"] = 7
        self.assertEqual("pass", choose(NextPilot(), packet, req).action_id)
        me["bf"][-1]["q"] = 3
        me["hand"] = [guard("hexproof")]
        self.assertEqual("pass", choose(NextPilot(), packet, req).action_id)

    def test_toughness_can_save_from_damage_but_not_unconditional_removal(self):
        packet, state, me, _ = duel()
        me["bf"].append(creature("body", 1, 3))
        me["hand"] = [spell("boost", "{G}", 1, {"modify_stats_until_end_of_turn": 2}, toughness=2)]
        req = decision("priority", ["pass", issue("boost", ["body"])])
        for ops, expected in (({"damage": 3}, "boost"), ({"damage": 1}, "pass"),
                              ({"damage": 5}, "pass"), ({"destroy": 0}, "pass")):
            state["stack"] = [dict(id="threat", ctl="B", kind="spell", targets=["body"], effects={"spell:front": ops})]
            with self.subTest(ops=ops):
                self.assertEqual(choose(NextPilot(), packet, req).action_id, expected)

    def test_prevention_distinguishes_life_poison_commander_and_unpreventable_damage(self):
        packet, state, me, rival = duel()
        me["hand"] = [spell("fog", "{G}", 1, {"create_damage_prevention_shield": 0}, prevent_combat=True)]
        req = decision("priority", ["pass", issue("fog")])
        self.assertEqual("pass", choose(NextPilot(), packet, req).action_id)
        me.update(poison=9)
        rival["bf"][0].update(k=["Infect"])
        self.assertEqual("fog", choose(NextPilot(), packet, req).action_id)
        rival["bf"][0].update(k=[], cmd=True, cid="a100bc28")
        me.update(poison=0, cmd_dmg=[dict(cid="a100bc28", amount=16)])
        self.assertEqual("fog", choose(NextPilot(), packet, req).action_id)
        me.update(life=5)
        rival["bf"][0].update(forecast={"static": {"unpreventable_combat": True}})
        self.assertEqual("pass", choose(NextPilot(), packet, req).action_id)


class NextTurnTests(TestCase):
    def test_reserve_only_a_payable_answer_that_prevents_the_next_loss(self):
        packet, state, me, rival = duel()
        state["turn"].update(active="A", phase="postcombat_main", step="main")
        state["combat"] = {}
        me.update(life=4, mana={}, bf=[dict(id=str(i), t="Land", produced_mana=["G"]) for i in range(3)])
        rival["bf"][0].update(k=["Flying"])
        spellbook = [creature("large", 6, 6, mv=3, m="{3}"), creature("small", 2, 2, mv=2, m="{2}")]
        prevent = spell("response", "{G}", 1, {"create_damage_prevention_shield": 0}, prevent_combat=True)
        me["hand"] = [*spellbook, prevent]
        request = decision("priority", ["pass", issue("large", price={"GENERIC": 3}),
                                         issue("small", price={"GENERIC": 2}), issue("response", price={"G": 1})])
        original = deepcopy((packet, request))
        self.assertEqual("small", choose(NextPilot(), packet, request).action_id)
        self.assertEqual(original, (packet, request))
        me["hand"][-1] = guard("indestructible", "hexproof")
        self.assertEqual("large", choose(NextPilot(), packet, request).action_id)
        me["hand"][-1] = prevent
        rival["bf"][0].update(forecast={"static": {"unpreventable_combat": True}})
        self.assertEqual("large", choose(NextPilot(), packet, request).action_id)

    def test_mana_development_unlocks_only_a_real_colored_cost(self):
        packet, state, me, rival = duel()
        state["turn"].update(active="A", phase="postcombat_main", step="main")
        state["combat"] = {}
        me.update(mana={}, bf=[dict(id=str(i), t="Land", produced_mana=["G"]) for i in range(2)])
        rival["bf"] = []
        mana = dict(id="rock", t="Artifact", m="{2}", mv=2, produced_mana=["G"],
                    forecast={"tap": {"mana_source": True}}, effects={"tap": {}})
        me["hand"] = [mana, creature("small", 2, 2, mv=2, m="{2}"), creature("finisher", 9, 9, mv=3, m="{2}{G}")]
        req = decision("priority", ["pass", issue("small", price={"GENERIC": 2}), issue("rock", price={"GENERIC": 2})])
        self.assertEqual("rock", choose(NextPilot(), packet, req).action_id)
        me["hand"][-1]["m"] = "{2}{R}"
        self.assertEqual("small", choose(NextPilot(), packet, req).action_id)
        me["hand"][-1]["m"] = "{2}{G}"
        me["hand"].append(dict(id="next", t="Land", produced_mana=["G"]))
        self.assertEqual("small", choose(NextPilot(), packet, req).action_id)

    def test_roles_and_saved_profile_ids_are_separate(self):
        self.assertIn("protection", roles(guard("hexproof", "indestructible"))[0])
        mana = dict(t="Enchantment — Aura", effects={"trig": {"attached_mana": 1}})
        self.assertIn("ramp", roles(mana)[0])
        self.assertNotIn("body", roles(mana)[1])
        self.assertEqual(4, local_ai_difficulty("none"))
        for level in range(1, 6):
            seat = CodexSeatConfig.local_ai(level)
            self.assertEqual((seat.model, seat.reasoning_effort), (LOCAL_AI_MODEL, f"local:{level}"))
            self.assertEqual(level, local_ai_difficulty(seat.reasoning_effort))
        self.assertNotEqual(NextPilot.implementation_id, LocalPilot.implementation_id)


class EngineWindowTests(TestCase):
    def test_heroic_intervention_needs_a_permanent_in_danger(self):
        decks = (
            make_deck("Shield", "Goreclaw, Terror of Qal Sisma", [("Forest", 98), ("Heroic Intervention", 1)]),
            make_deck("Pressure", "Questing Beast", [("Forest", 97), ("Craw Wurm", 1), ("Beast Within", 1)]),
        )
        attempts = []
        prepared = {}
        with offline(attempts), CardDatabase(DB_PATH) as db:
            for land_threat in (False, True):
                table = Table(make_session(db, *decks, seed=91, players=2, prepared_rules_by_players=prepared), "AB", 1)
                response, = table.hand(0, "GG", "Heroic Intervention")
                if land_threat:
                    ref, = table.hand(1, "GGG", "Beast Within")
                    land = table.state.cards[table.player(0).zones["battlefield"][0]]
                    table.start()
                    table.submit(cast(ref, land.ref))
                else:
                    attacker, = table.cards(1, "Craw Wurm")
                    table.attack(0, attacker)
                table.pass_to(0)
                table.seat_solver()
                packet = table.packet()
                obs, request = inputs(table, packet)
                self.assertNotIn("hand", obs["state"]["players"]["B"])
                before = authoritative_state_hash(table.state)
                for level in range(1, 6):
                    with self.subTest(level=level, land_threat=land_threat):
                        reply = choose(pilot(level), obs, request)
                        self.assertEqual("cast:" + response if land_threat else "pass", reply.action_id)
                        self.assertFalse(reply.automatic_fallback)
                        self.assertEqual(before, authoritative_state_hash(table.state))
                table.submit((reply.action_id, reply.choices), packet)
        self.assertFalse(attempts)
