"""Disclosed effects determine who benefits and when a response is worth a card."""
from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from common import (DB_PATH, add_fixture_permanent, make_rules_fixture_session,
                    pass_fixture_stack, prepare_fixture_main_phase, register_current_fixture_programs)
from quorune import CardDatabase
from quorune.local_ai import LocalPilot
from quorune.local_ai_features import enrich_observation
from quorune.local_ai_next import NextPilot
from quorune.local_ai_observation import enrich_observation as enrich
from quorune.semantics import SemanticRegistry
from session_fixture_support import add_state_card, make_deck
from test_local_ai import choose, creature, decision, position
from test_local_ai_policy import issue, spell


def pilot(level):
    return NextPilot() if level == 5 else LocalPilot(difficulty=level)


def table():
    data = position()
    state = data["state"]
    state["turn"].update(phase="precombat_main", step="main")
    state["players"]["A"].update(mana={"G": 4}, life=40)
    state["players"]["B"].update(life=40)
    del state["players"]["C"]
    return data


class TargetIntentTests(TestCase):
    def test_hybrid_trick_requires_an_opposing_threat_even_above_our_own_spell(self):
        data = table()
        state = data["state"]
        state["players"]["A"].update(
            bf=[creature("big", 7, 8), creature("fighter", 4, 4, k=["deathtouch"])],
            hand=[spell("guard", "{G}", 1, {"modify_stats_until_end_of_turn": 2,
                                             "grant_keyword_until_end_of_turn": 0}, granted="hexproof", toughness=2)],
        )
        state["players"]["B"]["bf"] = [creature("other", 2, 2, tap=True)]
        req = decision("priority", ["pass", issue("guard", ["big", "fighter"])])
        ours = dict(id="source", ctl="A", kind="spell", targets=["fighter", "other"],
                    effects={"spell:front": {"creature_power_damage": 0}})
        theirs = dict(id="response", ctl="B", kind="spell", targets=["other"],
                      effects={"spell:front": {"grant_keyword_until_end_of_turn": 0}})
        removal = dict(id="kill", ctl="B", kind="spell", targets=["fighter"],
                       effects={"spell:front": {"destroy": 0}})
        for level in range(1, 6):
            with self.subTest(level=level):
                for stack in ([theirs, ours], [ours], [theirs], []):
                    state["stack"] = stack
                    self.assertEqual("pass", choose(pilot(level), data, req).action_id)
                state["stack"] = [theirs, removal, ours]
                reply = choose(pilot(level), data, req)
                self.assertEqual("guard", reply.action_id)
                self.assertEqual({"t": ["fighter"]}, reply.choices["targets"])

    def test_combat_finisher_and_direct_damage_are_still_available(self):
        data = table()
        state = data["state"]
        state["turn"].update(phase="combat", step="declare_blockers")
        state["players"]["B"]["life"] = 4
        state["combat"] = {"atk": {"a": "B"}, "blk": {}}
        state["players"]["A"]["hand"] = [
            spell("buff", "{G}", 1, {"modify_stats_until_end_of_turn": 2,
                                     "grant_keyword_until_end_of_turn": 0}, granted="hexproof", toughness=2),
            spell("burn", "{R}", 1, {"damage": 4}, targets_players=True),
        ]
        for level in range(1, 6):
            with self.subTest(level=level):
                req = decision("priority", ["pass", issue("buff", ["a"])])
                self.assertEqual("buff", choose(pilot(level), data, req).action_id)
                req = decision("priority", ["pass", issue("burn", ["B"])])
                self.assertEqual("burn", choose(pilot(level), data, req).action_id)


class AuraRecipientTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.addClassCleanup(cls.db.close)
        cls.semantics = SemanticRegistry()
        names = ("Wild Growth", "Utopia Sprawl", "Fertile Ground", "Pacifism", "Spreading Seas",
                 "Darksteel Mutation", "Rancor", "Control Magic", "Dead Weight")
        cards = [cls.db.lookup(name, fuzzy=False) for name in names]
        register_current_fixture_programs(cls.db, cls.semantics, cards)
        packet = {"defs": [{"cid": c.oracle_id[:8], "n": c.name, "t": c.type_line} for c in cards]}
        enrich_observation(packet, cls.db, cls.semantics)
        cls.definitions = {row["n"]: row for row in packet["defs"]}

    def check_recipient(self, definition, *, our_side, land=True):
        data = table()
        state = data["state"]
        # The AI should not need card names or rules text after enrichment.
        data["defs"] = [{k: v for k, v in definition.items() if k != "n"}]
        state["players"]["A"]["hand"] = [{"id": "aura", "cid": definition["cid"]}]
        ours = {"id": "ours", "t": "Land — Forest"} if land else creature("ours", 3, 3)
        enemy = {"id": "enemy", "t": "Land — Forest"} if land else creature("enemy", 7, 7)
        state["players"]["A"]["bf"] = [{**ours, "owner": "B", "ctl": "A"}]
        state["players"]["B"]["bf"] = [{**enemy, "owner": "A", "ctl": "B"}]
        good, bad = ("ours", "enemy") if our_side else ("enemy", "ours")
        before = deepcopy(data)
        for level in range(1, 6):
            with self.subTest(level=level):
                req = decision("priority", ["pass", issue("aura", [bad, good])])
                reply = choose(pilot(level), data, req)
                self.assertEqual("aura", reply.action_id)
                self.assertEqual({"t": [good]}, reply.choices["targets"])
                req = decision("priority", ["pass", issue("aura", [bad])])
                self.assertEqual("pass", choose(pilot(level), data, req).action_id)
                self.assertEqual(before, data)

    def test_compiled_land_production_and_type_replacement(self):
        for name in ("Wild Growth", "Utopia Sprawl", "Fertile Ground", "Spreading Seas"):
            with self.subTest(name=name):
                self.check_recipient(self.definitions[name], our_side=name != "Spreading Seas")

    def test_hostile_effects_take_precedence_over_incidental_benefits(self):
        for name in ("Pacifism", "Darksteel Mutation", "Rancor", "Control Magic", "Dead Weight"):
            with self.subTest(name=name):
                self.check_recipient(self.definitions[name], our_side=name == "Rancor", land=False)

    def test_cast_and_resolve_mana_aura_from_an_engine_issued_offer(self):
        game = make_rules_fixture_session(
            self.db, make_deck("Green", "Goreclaw, Terror of Qal Sisma", [("Forest", 99)]),
            make_deck("White", "Sram, Senior Edificer", [("Plains", 99)]), seed=871, players=2,
        )
        land = add_fixture_permanent(game.engine, self.db, seat="A", name="Forest", ref="our-land")
        enemy = add_fixture_permanent(game.engine, self.db, seat="B", name="Plains", ref="their-land")
        record = self.db.lookup("Wild Growth", fuzzy=False)
        register_current_fixture_programs(self.db, game.engine.semantics, (record,), profile=game.state.config.review_profile)
        aura = add_state_card(game.state, object_id="fixture:ramp", ref="ramp", oracle_id=record.oracle_id,
                              printed_name=record.name, zone="hand", owner="A")
        game.state.players["A"].land_plays_remaining = 0
        game.state.players["A"].mana_pool["G"] = 1
        prepare_fixture_main_phase(game, "A")
        packet = game.packet("pilot:A", full=True, cursor_key="ramp")
        enrich_observation(packet, self.db, game.engine.semantics)
        req = packet.pop("decision")
        req.pop("cap")
        offered = next(row for row in req["legal_actions"] if row["id"] == "cast:ramp")
        group, = offered["cost_options"][0]["target_schema"]["groups"]
        self.assertCountEqual([land.ref, enemy.ref], group["legal_refs"])
        for level in range(1, 6):
            with self.subTest(level=level):
                reply = choose(pilot(level), packet, req)
                self.assertEqual("cast:ramp", reply.action_id)
                self.assertEqual({group["id"]: [land.ref]}, reply.choices["targets"])
        accepted = game.act("pilot:A", {"action_id": reply.action_id, **reply.choices})
        self.assertTrue(accepted.ok, accepted.summary)
        pass_fixture_stack(game)
        self.assertEqual(land.object_id, game.state.cards[aura.object_id].attached_to)

    def test_granted_mana_ability_helps_the_controller_of_the_enchanted_land(self):
        fragment = {"kind": "granted_activated", "value": {"mana_ability": True}}
        handler = {"handler_id": "continuous.attached.fixed-characteristics.v1",
                   "modifier": {"add_ability_fragments": [fragment]}}
        program = SimpleNamespace(ability_id="static", active_zone="battlefield",
                                  event="characteristics.evaluate", handlers=[handler], effects=[], target_schema=None)
        record = SimpleNamespace(oracle_id="abcdef12-0000-0000-0000-000000000000")
        definition = {"cid": "abcdef12", "n": "Disclosed card", "t": "Enchantment — Aura"}
        enrich({"defs": [definition]}, SimpleNamespace(lookup=lambda name, fuzzy: record),
               SimpleNamespace(programs_for_oracle=lambda oid: [program]))
        self.check_recipient(definition, our_side=True)
