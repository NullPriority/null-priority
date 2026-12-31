"""Mechanic-level contracts at the authenticated form and PilotProvider boundaries."""
from copy import deepcopy
from types import SimpleNamespace
from random import getstate
from unittest import TestCase

from common import load_assets, make_session
from native_database_fixture import native_database_teardown
from quorune.choice_forms import build_action_form, delegated_choice_fields
from quorune.local_ai import LocalPilot, NoLegalResponse, enrich_observation
from quorune.pilot import PilotMemory
from quorune.projection_decisions import _present_library_bounds
from quorune.record_checkpoint import authoritative_state_hash
from scripts.local_ai_eval import offline


def creature(ref, p, q, **extra):
    return {"id": ref, "p": p, "q": q, "t": "Creature — Elf", **extra}


def position():
    return {"principal": "pilot:A", "state": {
        "turn": {"seq": 7, "active": "A"}, "game": {"id": "unit"},
        "players": {"A": {"life": 6, "bf": [creature("a", 2, 3)], "hand": []},
                    "B": {"life": 13, "bf": [creature("b", 1, 1)]},
                    "C": {"life": 4, "bf": [creature("c", 5, 4)]},
                    "D": {"life": 1, "in": 0, "bf": []}},
    }}


def decision(kind, actions, **context):
    offered = []
    for row in actions:
        action = {"action": row, "id": row} if isinstance(row, str) else row.copy()
        form = build_action_form(action, decision_kind=kind, context=context)
        if form:
            action["form"] = form
        offered.append(action)
    return dict(id="d", kind=kind, actor="A", ctx=context, legal_actions=offered)


def choose(pilot, packet, request):
    response = pilot.decide(packet, request, PilotMemory())
    response.validate()
    offer = next(a for a in request["legal_actions"] if a["id"] == response.action_id)
    allowed = delegated_choice_fields(offer, decision_kind=request["kind"], context=request["ctx"])
    if not set(response.choices) <= allowed:
        raise AssertionError("Pilot wrote beyond its form")
    return response


def target(refs, name="t", **fields):
    return {"id": name, "min": 1, "max": 1, "legal_refs": refs, **fields}


class LocalPilotTests(TestCase):
    def setUp(self):
        self.obs = position()
        self.pilot = LocalPilot()

    def form(self, schema, kind="semantic.choice", **context):
        return choose(self.pilot, self.obs, decision(kind, [
            {"id": "choose", "action": "choose", "choice_schema": schema}
        ], **context)).choices

    def test_develop_before_equal_price_trade_and_observe_again(self):
        spell = dict(id="cast", action="cast", card="x")
        request = decision("priority", ["pass", "concede", spell, dict(id="land", action="play_land", card="land")])
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "land")
        self.assertEqual(choose(self.pilot, self.obs, decision("priority", ["pass", spell])).action_id, "cast")

    def test_cheap_and_enhanced_equally_priced_options(self):
        hand = self.obs["state"]["players"]["A"]["hand"]
        hand.extend([{"id": "grow", "mv": 1, "effects": {"spell:front": {"grant_keyword_until_end_of_turn": 1}}},
                     {"id": "bolt", "mv": 1, "effects": {"spell:front": {"damage": 4}}}])
        request = decision("priority", ["pass", *[
            dict(id=r, action="cast", card=r, target_schema={"groups": [target(refs)]})
            for r, refs in (("grow", ["a"]), ("bolt", ["a", "b", "B", "C"]))
        ]])
        # The first-offer baseline and mana-efficiency tier diverge here.
        self.assertEqual(choose(LocalPilot(difficulty=1), self.obs, request).action_id, "grow")
        self.assertEqual(choose(LocalPilot(enhanced=False), self.obs, request).action_id, "bolt")
        best = choose(self.pilot, self.obs, request)
        self.assertEqual((best.action_id, best.choices["targets"]), ("bolt", {"t": ["C"]}))
        self.obs["state"]["stack"] = [{"id": "s", "ctl": "B", "targets": ["a"]}]
        self.obs["state"]["players"]["C"]["life"] = 24
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "grow")

    def test_empty_target_avoids_exiling_a_real_card(self):
        cast = dict(id="cast", action="cast", target_schema={"groups": [target([], min=0)]},
                    cost_options=[{"id": "alternate", "choice_schema": {
                        "exile_cards": {"legal_refs": ["x"], "count": 1}}}])
        self.assertEqual(choose(self.pilot, self.obs, decision("priority", ["pass", cast])).action_id, "pass")

    def hand_credit_offer(self, maximum):
        credit = {"type": "object_ref_array", "minimum": 0, "maximum": 3, "legal_refs": ["p", "q", "r"],
                  "zone": "hand", "destination": "exile", "payment": "exile", "generic_credit_per_card": 2}
        return decision("priority", [dict(id="cast", action="cast", cost_options=[{
            "id": "normal", "choice_schema": {
                "exile_cards": credit, "x": {"type": "integer", "minimum": 0, "maximum": maximum},
            },
            "target_schema": {"groups": [target(["b", "c"], min=0, max=2, maximum_from="x")]},
        }])])

    def test_unspent_hand_credit_limits_x_before_target_selection(self):
        for maximum, expected in ((6, 0), (7, 1), (8, 2)):
            with self.subTest(maximum=maximum):
                request = self.hand_credit_offer(maximum)
                fields = request["legal_actions"][0]["form"]["variants"]["options"][0]["fields"]
                fields[0], fields[1] = fields[1], fields[0]
                before = deepcopy(request)
                answer = choose(LocalPilot(), self.obs, request).choices
                self.assertEqual((answer["x"], answer["exile_cards"]), (expected, []))
                self.assertLessEqual(len(answer["targets"]["t"]), expected)
                self.assertEqual(request, before)

    def test_hand_credit_counts_only_paid_refs_and_covers_a_base_tax(self):
        request = self.hand_credit_offer(7)
        fields = request["legal_actions"][0]["form"]["variants"]["options"][0]["fields"]
        payment = next(field for field in fields if field["name"] == "exile_cards")
        payment["payment_refs"] = ["q"]
        answer = choose(self.pilot, self.obs, request).choices
        self.assertEqual((answer["x"], answer["exile_cards"]), (3, ["q"]))
        payment["payment_refs"] = ["stale"]
        answer = choose(LocalPilot(), self.obs, request).choices
        self.assertEqual((answer["x"], answer["exile_cards"]), (1, []))
        # Three cards supply six mana of credit, with one spent on a tax.
        answer = choose(LocalPilot(), self.obs, self.hand_credit_offer(5)).choices
        self.assertEqual((answer["x"], answer["exile_cards"]), (1, ["p"]))

    def test_inconsistent_hand_credit_price_cannot_authorize_a_larger_x(self):
        request = self.hand_credit_offer(7)
        cast = request["legal_actions"][0]
        fields = cast["form"]["variants"]["options"][0]["fields"]
        next(f for f in fields if f["name"] == "x")["maximum"] = 9
        request["legal_actions"].append({"id": "pass", "action": "pass"})
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "pass")

    def test_forced_cost_and_dependent_choices(self):
        cast = dict(id="cast", action="cast", cost_options=[{"id": "pitch", "choice_schema": {
            "exile_cards": {"count": 2, "legal_refs": ["1", "2", "3"]},
            "x": {"type": "integer", "minimum": 1, "maximum": 3},
            "mana_output": {"type": "mana_bundle", "allowed_colors": ["G"], "count_parameter": "x"},
        }}])
        answer = choose(self.pilot, self.obs, decision("priority", [cast])).choices
        self.assertEqual(answer, {"cost_option": "pitch", "x": 3, "exile_cards": ["1", "2"], "mana_output": {"G": 3}})
        dest = self.form({"target": {"target_schema": {"groups": [target(["c"])]}}})
        self.assertEqual(dest, {"target": {"t": ["c"]}})
        fields = self.form({"targets": {"target_schema": {"groups": [target(["c"])]}},
                            "cost_cards": {"legal_refs": ["x", "y"], "count": 1, "legal_refs_by_target": {"c": ["y"]}}})
        self.assertEqual(fields["cost_cards"], ["y"])

    def test_distinct_modal_target_repair_and_allocation(self):
        request = decision("semantic.target", [dict(id="choose", action="choose", target_schema={
            "legal_modes": ["m1", "m2"], "mode_count": 2, "globally_distinct": True,
            "mode_schemas": {"m1": {"groups": [target(["b", "c"], "left")]},
                             "m2": {"groups": [target(["c"], "right")]}},
            "damage_allocation": {"schema_version": 1, "total": 4}})])
        result = choose(self.pilot, self.obs, request).choices
        self.assertEqual(result["targets"], {"left": ["b"], "right": ["c"]})
        self.assertEqual(result["modes"], ["m1", "m2"])
        self.assertEqual(result["damage_allocation"], {"b": 3, "c": 1})
        self.assertGreater(self.pilot.last_metrics["expansions"], 3)

    def test_budget_relation_and_forced_target(self):
        schema = {"groups": [target(["b", "c"], max=2, mana_value_budget={"values": {"b": 1, "c": 5}, "maximum": 5})],
                  "target_choice_requirement": {"legal_refs": ["b"]}}
        request = decision("semantic.target", [dict(id="choose", action="choose", target_schema=schema)])
        self.assertEqual(choose(self.pilot, self.obs, request).choices["targets"], {"t": ["b"]})
        schema = {"groups": [target(["B"], "seat"), target(["b", "c"], "body")],
                  "same_player_groups": [["seat", "body"]]}
        request = decision("semantic.target", [dict(id="choose", action="choose", target_schema=schema)])
        self.assertEqual(choose(self.pilot, self.obs, request).choices["targets"]["body"], ["b"])

    def test_decline_and_mandatory_boolean(self):
        self.assertEqual(self.form({"pay_life": {"type": "boolean", "optional": True}}), {"pay_life": False})
        self.assertEqual(self.form({"pay": {"legal_values": [True]}}), {"pay": True})
        self.assertEqual(self.form({"field": "choice", "legal_values": ["G", "U"]}), {"choice": "G"})

    def test_missing_draw_identity_is_neither_a_card_nor_a_target(self):
        self.obs["state"]["players"]["A"]["hand"] = [{"fd": 1, "n": "?", "held_during": "draw"}]
        request = decision("priority", ["pass", "concede"])
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "pass")

    def test_mulligan_and_ordered_bottom(self):
        request = decision("mulligan.declare", ["keep", "mulligan"], signals={"lands": 0})
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "mulligan")
        request["ctx"]["mulligans_taken"] = 3
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "keep")
        request = decision("mulligan.bottom", ["bottom"], count=2, hand=[{"id": r} for r in "xyz"])
        self.assertEqual(choose(self.pilot, self.obs, request).choices["cards"], ["x", "y"])

    def test_commander_and_trigger_order(self):
        request = decision("state.commander_zone", [dict(id=i, action="choose") for i in ("remain", "command")])
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "command")
        request = decision("trigger.order", ["order"], triggers=[{"id": r} for r in "XYZ"])
        self.assertCountEqual(choose(self.pilot, self.obs, request).choices["triggers"], list("XYZ"))

    def test_dependent_prevention_and_partition(self):
        choice = self.form({"replacement_event": {"legal_values": ["e"]},
                            "replacement": {"legal_values": ["a", "b"]},
                            "prevention_allocation": {"shape": "quantity_map", "legal_refs": [], "maximum_total": 0}},
                           kind="replacement.order", event_effect_options={"e": ["b"]},
                           prevention_allocations={"b": {"required": True, "available": 5, "events": [
                               {"event_id": "e", "amount": 3, "unpreventable": False},
                               {"event_id": "f", "amount": 4, "unpreventable": False}]}})
        self.assertEqual(choice, {"replacement_event": "e", "replacement": "b",
                                  "prevention_allocation": {"e": 3, "f": 2}})
        answer = self.form({"cards": {"shape": "ordered_partition", "legal_refs": ["b", "c"],
                                       "partitions": {"top": {"minimum": 1}, "bottom": {"minimum": 1}}}})
        self.assertEqual(answer["cards"], {"top": ["c"], "bottom": ["b"]})

    def test_attack_requirement_menace_and_damage(self):
        request = decision("combat.attackers", ["attack"], candidates=["a"], defenders=["C", "B"],
                           declaration_constraints={"domains": {"a": ["B", "C"]}, "maximum_requirements": 1,
                           "requirements": [{"id": "r", "kind": "choose_option", "variable": "a", "option": "C"}]})
        self.assertEqual(choose(self.pilot, self.obs, request).choices, {"attackers": {"a": "C"}})
        request = decision("combat.blockers", ["block"], blockers=["a"], legal_blocks={"a": ["c"]},
                           minimum_blockers={"c": 2})
        self.assertEqual(choose(self.pilot, self.obs, request).choices, {"blocks": {}})
        self.obs["state"]["players"]["A"]["life"] = 1
        request["ctx"]["minimum_blockers"] = {}
        request = decision("combat.blockers", ["block"], blockers=["a"], legal_blocks={"a": ["c"]})
        self.assertEqual(choose(self.pilot, self.obs, request).choices, {"blocks": {"a": "c"}})
        damage = decision("combat.damage", ["assign_damage"], combat={"damage_sources": {"a": {"power": 2, "targets": ["b"]}}})
        self.assertEqual(choose(self.pilot, self.obs, damage).choices["assignments"], [{"source": "a", "target": "b", "amount": 2}])

    def test_aggregate_lethal_despite_one_blocker(self):
        players = self.obs["state"]["players"]
        for amount in range(1, 5):
            with self.subTest(amount=amount):
                players["A"]["bf"] = [creature(r, amount, amount) for r in ("first", "second")]
                players["B"].update(life=amount, bf=[creature("b", amount + 3, amount + 3)])
                request = decision("combat.attackers", ["attack"], candidates=["first", "second"], defenders=["B"])
                self.assertEqual(choose(self.pilot, self.obs, request).choices["attackers"], {"first": "B", "second": "B"})
                players["B"]["life"] = 20
                self.assertEqual(choose(self.pilot, self.obs, request).choices["attackers"], {})

    def test_choose_one_visible_lethal_and_save_other_blocker(self):
        players = self.obs["state"]["players"]
        players["A"]["bf"] = [creature("cmd", 3, 3, cmd=True, cmd_id="commander:A:1"), creature("spare", 2, 2)]
        players["C"].update(life=40, cmd_dmg=[{"cid": "commander:A:1", "amount": 18}], bf=[])
        request = decision("combat.attackers", ["attack"], candidates=["cmd", "spare"], defenders=["B", "C"])
        self.assertEqual(choose(self.pilot, self.obs, request).choices["attackers"], {"cmd": "C"})
        players["C"]["cmd_dmg"] = []
        players["A"]["bf"][0] = creature("cmd", 3, 3, k=["Infect"])
        players["C"]["poison"] = 8
        self.assertEqual(choose(self.pilot, self.obs, request).choices["attackers"], {"cmd": "C"})

    def test_long_menu_no_implicit_limit_and_deadline(self):
        request = decision("priority", ["pass", *[dict(id=str(i), action="cast", card=str(i)) for i in range(350)]])
        self.obs["state"]["players"]["A"]["hand"] = [creature("349", 20, 20)]
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "349")
        self.assertEqual(self.pilot.last_metrics["candidates"], 351)
        short = LocalPilot(max_expansions=0)
        self.assertEqual(choose(short, self.obs, request).action_id, "pass")
        self.assertTrue(short.last_metrics["budget_exhausted"])
        with self.assertRaises(InterruptedError):
            choose(LocalPilot(cancelled=lambda: True), self.obs, request)
        with self.assertRaises(NoLegalResponse):
            choose(self.pilot, self.obs, decision("priority", ["concede"]))

    def test_repeat_guard_and_isolation(self):
        request = decision("priority", ["pass", dict(id="pump", action="activate", source="a", cost_summary={"m": 1})])
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "pump")
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "pass")
        self.assertEqual(choose(LocalPilot(), self.obs, request).action_id, "pump")
        self.obs["state"]["turn"]["seq"] += 1
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "pump")
        self.obs["retry"] = {"attempt": 2}
        self.assertTrue(choose(LocalPilot(), self.obs, request).automatic_fallback)


    def test_projected_library_limits_and_eligibility_are_actor_only(self):
        ctx = {"operation": "fixed_library_selection"}
        schema = {"field": "cards", "shape": "ordered_partition", "legal_refs": ["b", "c"],
                  "partitions": {"hand": {"order": "selection_order"}, "bottom": {"order": "bottom_to_top"}}}
        request = decision("semantic.choice", [{"id": "choose", "action": "choose", "choice_schema": schema}], **ctx)
        form = request["legal_actions"][0]["form"]
        effect = {"op": ctx["operation"], "_choice_actor": "A", "_effective_minimum": 1,
                  "_effective_maximum": 1, "selection_policy": "optional_slots",
                  "_eligible_groups": [["b", "concealed"]]}
        pending = SimpleNamespace(continuation={"effect": effect})
        original = deepcopy(form)
        _present_library_bounds(pending, "B", form)
        self.assertEqual(form, original)
        _present_library_bounds(pending, "A", form)
        self.assertNotIn("concealed", str(form))
        self.assertNotIn("maximum", schema["partitions"]["hand"])
        self.assertEqual(choose(self.pilot, self.obs, request).choices["cards"], {"hand": ["b"], "bottom": ["c"]})
        raw = {"field": "cards", "legal_refs": ["x", "y", "z"]}
        request = decision("semantic.choice", [{"id": "choose", "action": "choose", "choice_schema": raw}], **ctx)
        effect["selection_policy"] = "fixed_any"
        _present_library_bounds(pending, "A", request["legal_actions"][0]["form"])
        self.assertEqual(len(choose(self.pilot, self.obs, request).choices["cards"]), 1)

    def test_equipment_and_modal_effect_polarity(self):
        player = self.obs["state"]["players"]["A"]
        player["bf"].append({"id": "gear", "t": "Artifact — Equipment", "effects": {"e": {"attach": 1}}})
        equip = dict(id="equip", action="activate", ability="e", source="gear", target_schema={"groups": [target(["a"])]})
        request = decision("priority", ["pass", equip])
        self.assertEqual(choose(self.pilot, self.obs, request).action_id, "equip")
        player["bf"][-1]["at"] = "a"
        self.assertEqual(choose(LocalPilot(), self.obs, request).action_id, "pass")
        modes = {"guard": {"grant_keyword_until_end_of_turn": 1}, "remove": {"destroy": 1}}
        player["hand"].append({"id": "s", "effects": {"spell:front": {"_modes": modes}}})
        spell = dict(id="spell", action="cast", card="s", target_schema={
            "legal_modes": list(modes), "mode_count": 1,
            "mode_schemas": {m: {"groups": [target(["c"])]} for m in modes}})
        request = decision("priority", ["pass", spell])
        self.assertEqual(choose(self.pilot, self.obs, request).choices["modes"], ["remove"])

    def test_sacrifice_power_and_mana_constraints(self):
        powers = {"a": 6, "b": 4, "c": 3, "d": 2, "e": -1}
        keep = self.form({"field": "keep", "type": "list", "optional": True},
                         creature_powers=powers, power_limit=4)["keep"]
        self.assertLessEqual(sum(powers[ref] for ref in keep), 4)
        self.assertIn("e", keep)
        cost = self.form({"field": "cards", "legal_refs": ["a", "b"]}, payment_kind="sacrifice", payable=True)
        self.assertEqual(cost, {"cards": ["b"]})
        for can_pay in (True, False):
            answer = self.form({"pay": {"legal_values": [True, False]}}, operation="ward_counter_unless_pay", payable=can_pay)
            self.assertEqual(answer["pay"], can_pay)

    def test_large_return_does_not_expand_the_power_set(self):
        cards = [creature(f"r{i}", 3, 3) for i in range(24)]
        refs = [row["id"] for row in cards]
        self.obs["state"]["players"]["A"]["gy"] = cards
        self.obs["state"]["stack"] = [{"id": "s", "ctl": "A", "effects": {"spell:front": {"reanimate": 1}}}]
        group = target(refs, min=0, max=24, mana_value_budget={"maximum": 4, "values": dict.fromkeys(refs, 3)})
        request = decision("semantic.target", [dict(id="choose", action="choose", target_schema={"groups": [group]})], stack="s")
        answer = choose(self.pilot, self.obs, request)
        self.assertEqual(len(answer.choices["targets"]["t"]), 1)
        self.assertLess(self.pilot.last_metrics["expansions"], 10)

    def test_delve_uses_advertised_cap_instead_of_already_discounted_price(self):
        refs = [f"g{i}" for i in range(15)]
        cast = dict(id="draw", action="cast", cost_options=[{
            "id": "normal", "requirements": {"GENERIC": 5, "U": 1}, "choice_schema": {
                "delve_cards": {"minimum": 0, "maximum": 7, "type": "object_ref_array",
                                "legal_refs": refs, "payment": "delve", "zone": "graveyard"}
            }}])
        result = choose(self.pilot, self.obs, decision("priority", ["pass", cast]))
        self.assertEqual(result.choices["delve_cards"], refs[:7])

    def test_mana_count_assignment_copy_retain_and_library_order(self):
        result = self.form({"mana_output": {"type": "mana_bundle", "total": 3, "allowed_colors": ["U", "G"]}})
        self.assertEqual(sum(result["mana_output"].values()), 3)
        result = self.form({"copy_targets": {"copy_count": 2, "may_retain_each_default": True}},
                           kind="semantic.storm", copies=[{"default_targets": ["b"]}, {"default_targets": ["b", "c"]}])
        self.assertEqual(result["copy_targets"], [[{"retain": 0}], [{"retain": 0}, {"retain": 1}]])
        result = self.form({"placements": {"shape": "object_map", "legal_refs": ["a", "b", "c"],
                                            "legal_values": ["top", "bottom"], "required": 3}})
        self.assertEqual(set(result["placements"]), {"a", "b", "c"})

    def test_substitute_scorer_receives_only_complete_offers(self):
        class PreferPass:
            def score(self, board, candidate):
                return int(candidate.kind == "pass"), "Exercise scorer substitution"
        request = decision("priority", ["pass", dict(id="land", action="play_land", card="land")])
        self.assertEqual(choose(LocalPilot(scorer=PreferPass()), self.obs, request).action_id, "pass")


class ProjectionInvarianceTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_concealed_zones_do_not_change_candidates_ranking_or_recovery(self):
        attempts = []
        with offline(attempts):
            session = make_session(self.db, self.mishra, self.zimone, seed=698, players=2)
            def observe(key):
                packet = session.packet("pilot:A", full=True, cursor_key=key)
                enrich_observation(packet, self.db, session.engine.semantics)
                decision = packet.pop("decision")
                decision.pop("cap")
                return packet, decision
            before = observe("before")
            zones = session.state.players["B"].zones
            zones["hand"][0], zones["library"][0] = zones["library"][0], zones["hand"][0]
            for zone in ("hand", "library"):
                session.state.cards[zones[zone][0]].zone = zone
            session.state.players["A"].zones["library"].reverse()
            after = observe("after")
            self.assertEqual(before, after)
            state, random = authoritative_state_hash(session.state), getstate()
            for options in ({}, {"random_seed": 5}, {"enhanced": False}):
                for retry in (False, True):
                    results = []
                    for packet, decision in (deepcopy(before), deepcopy(after)):
                        if retry:
                            packet["retry"] = {"attempt": 2}
                        pilot = LocalPilot(**options)
                        response = choose(pilot, packet, decision)
                        results.append((response, pilot.last_metrics))
                    self.assertEqual(*results)
            self.assertEqual(state, authoritative_state_hash(session.state))
            self.assertEqual(random, getstate())
        self.assertEqual(attempts, [])
