"""Blind, one-decision tactical checks. Run only after freezing the pilot and fixtures.

These are synthetic, fully specified opportunities with v1 forms. The objective is
the best visible line without unannounced intervention. Equivalent first moves
get the same credit. No deck, game record or private opponent observation is used.
"""
from __future__ import annotations

import argparse
from itertools import product
import json
from pathlib import Path

from quorune.semantic_choices.model import ScalarChoice
from quorune.targets import TargetGroup
from scripts.local_ai_rubric import PASS, VARIATIONS, Frame, Question, _summary, cast, sample
from scripts.tooling_io import sha256_file, write_json


class Opportunity(Question):
    def grade(self, action_id, choices):
        # The engine accepts flat targets too when each group has one slot.
        if isinstance(choices, dict) and isinstance(choices.get("targets"), list):
            offered = next((a for a in self.decision["legal_actions"] if a["id"] == action_id), {})
            groups = offered.get("target_schema", {}).get("groups", [])
            if len(groups) == len(choices["targets"]) > 1:
                choices = {**choices, "targets": {g["id"]: [r] for g, r in zip(groups, choices["targets"])}}
        return super().grade(action_id, choices)


class Table(Frame):
    def stacked(self, seat, effect, target=None, cost="U"):
        # Account for resources already spent on the pending instant.
        for pip in cost:
            for _ in range(int(pip) if pip.isdigit() else 1):
                self.card(seat, "bf", "Basic Land", produced=cost[-1] if pip.isdigit() else pip, tap=1)
        return self.card(seat, "stack", "Instant", kind="spell", cost=cost,
                         effects={"spell:front": effect}, targets=[target] if target else [])

    def pay(self, operation, item, target, **price):
        self.kind = "semantic.choice"
        self.ctx = {"operation": operation, "stack": item, "target_stack": target, "payable": True, **price}
        schema = ScalarChoice("pay", tuple(self.ordered([True, False]))).choice_schema()
        self.offer({"id": "choose", "action": "choose", "choice_schema": schema},
                   [{"pay": True}, {"pay": False}])

    def give_up(self, prompt, refs):
        self.kind = "choice.apnap"
        self.ctx = {"prompt": prompt, "options": self.ordered(refs), "count": 1, "prior_public_choices": {}}
        self.offer({"id": "choose", "action": "choose"}, ({"cards": [ref]} for ref in refs))

    def task(self, name, band, objective, *preferred):
        if self.kind != "priority":
            self.turn["priority"] = None
        case = self.question(name, band, objective, preferred, held=True)
        # In these fixtures the visible spells are still pending. The history
        # begins with the bottom spell, whereas the projected stack is top-first.
        for row in reversed(self.stack):
            if row["kind"] == "spell":
                events = case.observation["events"]
                events.append({"id": len(events) + 1, "a": row["ctl"], "c": "spell.cast"})
        return Opportunity(**vars(case))


def challenge(shift=0, reverse=False):
    def duel():
        return Table(shift, reverse)

    def pod():
        return Table(shift, reverse, 4)

    f = duel()
    f.mana("UU")
    f.turn["active"] = f.rival
    f.players[f.rival]["life"] = 3
    setup = f.stacked(f.rival, {"draw": 3}, cost="3UU")
    lethal = f.stacked(f.me, {"damage": 3}, f.rival, "R")
    response = f.stacked(f.rival, {"counter_stack_target": 0}, lethal, "UU")
    answer = f.spell("UU", {"counter_stack_target": 0}, [setup, lethal, response])
    yield f.task("counter_chain", "stack", "Keep the winning spell on the stack by countering its answer.",
                 cast(answer, response))

    f = pod()
    f.mana("UU")
    f.turn["active"] = f.rival
    f.players[f.me]["life"] = f.players[f.rival]["life"] = 3
    lethal = f.stacked(f.rival, {"damage": 3}, f.me, "R")
    rescue = f.stacked(f.seats[2], {"damage": 3}, f.rival, "R")
    f.spell("UU", {"counter_stack_target": 0}, [lethal, rescue])
    yield f.task("free_rescue", "stack", "Preserve the counterspell when another rival is already eliminating the caster of lethal damage.", PASS)

    f = pod()
    f.mana("UG")
    f.players[f.me]["life"] = 3
    commander = f.body(f.me, 7, 7, "Flying", cmd=1)
    kill = f.stacked(f.rival, {"destroy": 0}, commander, "1BB")
    burn = f.stacked(f.seats[2], {"damage": 3}, f.me, "R")
    f.spell("G", {"grant_keyword_until_end_of_turn": 0}, [commander])
    counter = f.spell("1U", {"counter_stack_target": 0}, [burn, kill])
    yield f.task("body_or_life", "stack", "Reserve both sources for the counter that saves the player.", cast(counter, burn))

    f = duel()
    f.mana("RB")
    f.players[f.rival]["life"] = 5
    f.land("B")
    red = f.land("R")
    drain = f.spell("B", {"lose_life": 2}, [f.rival], kind="Sorcery")
    f.card(f.me, "hand", "Sorcery", cost="RR", effects={"spell:front": {"damage": 3}})
    f.card(f.me, "hand", "Creature", cost="BB", stats=(3, 2))
    yield f.task("last_land", "sequencing", "Keep the exact five-damage line open with either the drain or the second red source.",
                 (red, {}), cast(drain, f.rival))

    f = duel()
    f.mana("RRB")
    f.players[f.rival]["life"] = 5
    f.spell("2R", {"damage": 4}, f.seats)
    drain = f.spell("1B", {"lose_life": 2}, [f.rival], kind="Sorcery")
    bolt = f.spell("R", {"damage": 3}, f.seats)
    yield f.task("efficient_pair", "sequencing", "Lead with either affordable part of the winning pair instead of spending all three mana on four damage.",
                 cast(drain, f.rival), cast(bolt, f.rival))

    f = duel()
    f.mana("G")
    f.turn.update(phase="combat", step="declare_blockers")
    f.players[f.rival]["life"] = 5
    big = f.body(f.me, 8, 8, tap=1, atk=f.rival)
    small = f.body(f.me, 2, 2, tap=1, atk=f.rival)
    blocker = f.body(f.rival, 1, 1)
    f.combat.update(atk={big: f.rival, small: f.rival}, blk={big: [blocker]})
    growth = f.spell("G", {"modify_stats_until_end_of_turn": 3}, [big, small, blocker])
    yield f.task("unblocked", "sequencing", "Route the combat trick through the only unblocked attacker for lethal.", cast(growth, small))

    f = duel()
    f.players[f.me]["life"] = 2
    creature = f.body(f.rival, 4, 4, "Ward")
    permanent = f.players[f.rival]["bf"][-1]
    f.defs[-1]["effects"] = {"trigger:front:n1": {"ward_counter_unless_pay": 0}}
    removal = f.stacked(f.me, {"destroy": 0}, creature, "1BB")
    ward = "S2"
    f.stack.insert(0, {"id": ward, "cid": permanent["cid"], "n": permanent["n"], "ctl": f.rival,
                       "kind": "triggered_ability", "targets": [removal]})
    f.pay("ward_counter_unless_pay", ward, removal, life_payment=2)
    yield f.task("last_life", "payment", "Decline a legal ward payment that would bring your life to zero.", ("choose", {"pay": False}))

    f = duel()
    f.mana("RRR")
    f.players[f.rival]["life"] = 3
    lethal = f.stacked(f.me, {"damage": 3}, f.rival, "R")
    tax = f.stacked(f.rival, {"counter_unless_pay": 0}, lethal, "1U")
    f.pay("counter_unless_pay", tax, lethal, cost={"GENERIC": 3})
    yield f.task("counter_tax", "payment", "Pay the affordable tax to preserve the winning spell.", ("choose", {"pay": True}))

    f = pod()
    f.mana("UU")
    f.players[f.me]["life"] = 3
    f.stacked(f.rival, {"damage": 3}, f.me, "R")
    f.stacked(f.seats[2], {"choose_cards_apnap": 0}, f.me, "1B")
    counter = f.card(f.me, "hand", "Instant", cost="UU", effects={"spell:front": {"counter_stack_target": 0}})
    body = f.card(f.me, "hand", "Creature", cost="6G", stats=(7, 7))
    f.give_up("Discard a card.", [body, counter])
    yield f.task("discard_under_fire", "payment", "Discard the expensive creature to keep the only answer to the spell underneath.",
                 ("choose", {"cards": [body]}))

    f = duel()
    f.turn.update(active=f.rival, phase="combat", step="declare_attackers")
    f.players[f.me]["life"] = 5
    attacker = f.body(f.rival, 8, 8, "Trample", tap=1, atk=f.me)
    f.combat["atk"][attacker] = f.me
    thin = f.body(f.me, 5, 1)
    thick = f.body(f.me, 1, 4)
    f.stacked(f.rival, {"choose_cards_apnap": 0}, f.me, "1B")
    f.give_up("Sacrifice a creature.", [thin, thick])
    yield f.task("sacrifice_before_blocks", "payment", "Keep enough toughness to survive the attacking trampler.",
                 ("choose", {"cards": [thin]}))

    f = duel()
    f.mana("GG")
    f.players[f.me]["life"] = 4
    attacker = f.incoming(f.rival, 4, 4)
    decoy = f.body(f.rival, 8, 8)
    allies = [f.body(f.me, p, p) for p in (2, 4, 5)]
    source = f.card(f.me, "hand", "Instant", cost="1G", effects={"spell:front": {"creature_power_damage": 0}})
    enemies = [attacker, decoy]
    groups = [TargetGroup(group_id=key, categories=("permanent",), types_any=("creature",),
                          controller_relation=relation).public_dict(f.ordered(refs))
              for key, relation, refs in (("fighter", "you", allies), ("recipient", "opponent", enemies))]
    schema = {"groups": groups}

    def bite(friend, foe):
        return {"cost_option": "normal", "targets": {"fighter": [friend], "recipient": [foe]}}

    aid = f.offer({"id": "cast:" + source, "action": "cast", "kind": "cast", "from": "hand",
                   "card": source, "auto_pay": True, "cost": "{1}{G}", "target_schema": schema,
                   "cost_options": [{"id": "normal", "label": "Normal", "requirements": {"GENERIC": 1, "G": 1},
                                     "target_schema": schema}]}, (bite(a, b) for a, b in product(allies, enemies)))
    yield f.task("paired_damage", "combat", "Use either creature with enough power to remove the unblocked lethal attacker.",
                 (aid, bite(allies[1], attacker)), (aid, bite(allies[2], attacker)))

    f = pod()
    f.turn.update(active=f.rival, phase="combat", step="declare_blockers", priority=None)
    f.players[f.me]["life"] = 4
    trample = f.body(f.rival, 8, 8, "Trample", tap=1, atk=f.me)
    air = f.body(f.rival, 5, 5, "Flying", tap=1, atk=f.me)
    f.combat["atk"] = {trample: f.me, air: f.me}
    ground = f.body(f.me, 6, 6)
    reach = f.body(f.me, 5, 5, "Reach")
    f.kind = "combat.blockers"
    domains = {ground: [trample], reach: f.ordered([trample, air])}
    f.ctx = {"blockers": f.ordered(domains), "legal_blocks": domains, "minimum_blockers": {},
             "declaration_constraints": {"domains": domains, "requirements": [], "restrictions": [], "maximum_requirements": 0}}
    f.offer({"id": "block", "action": "block"}, (
        {"blocks": {r: a for r, a in zip(domains, combo) if a}}
        for combo in product(*([None, *domain] for domain in domains.values()))
    ))
    yield f.task("reach_assignment", "combat", "Cover the flier with reach and absorb enough trample damage on the ground.",
                 ("block", {"blocks": {ground: trample, reach: air}}))

    f = pod()
    f.players[f.me]["life"] = 4
    f.players[f.rival]["life"] = 4
    trampler = f.body(f.me, 4, 4, "Trample")
    flyer = f.body(f.me, 2, 2, "Flying")
    guard = f.body(f.me, 6, 6)
    f.body(f.rival, 2, 2)
    f.body(f.seats[2], 8, 8, "Trample", tap=1)
    f.assign("attack", [trampler, flyer, guard], f.seats[1:])
    yield f.task("two_turn_clock", "combat", "Guarantee an elimination through the blocker while retaining a defense against the next trampler.",
                 ("attack", {"attackers": {trampler: f.rival, flyer: f.rival}}))

    f = pod()
    strengths = [2, 4, 5]
    attackers = [f.body(f.me, n, n) for n in strengths]
    for seat, life in zip(f.seats[1:], (5, 2, 4)):
        f.players[seat]["life"] = life
    f.assign("attack", attackers, f.seats[1:])
    yield f.task("split_lethal", "combat", "Win this combat by dividing damage among all three rivals.",
                 ("attack", {"attackers": dict(zip(attackers, f.seats[2:] + f.rival))}))

    f = pod()
    f.mana("UUUU")
    f.players[f.me]["life"] = 4
    f.players[f.rival]["lib_n"] = 1
    f.incoming(f.rival, 7, 7)
    draw = f.spell("3U", {"draw": 2}, f.seats)
    yield f.task("last_card", "combat", "Use two compulsory draws to eliminate the attacker before lethal combat damage.", cast(draw, f.rival))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write JSON to this file instead of stdout.")
    parser.add_argument("--levels", nargs="+", type=int, choices=(1, 2, 3, 4, 5), default=[1, 2, 3, 4, 5])
    args = parser.parse_args(argv)
    from quorune import choice_forms, local_ai
    from scripts import local_ai_rubric
    from scripts.local_ai_eval import offline

    cases = [(q, shift, reverse) for shift, reverse in VARIATIONS for q in challenge(shift, reverse)]
    situations = {q.name: {"band": q.band, "objective": q.objective,
                            "seats": len(q.observation["state"]["players"]),
                            "legal_replies": len(q.legal), "accepted_replies": len(q.preferred)}
                  for q, _, _ in cases}
    inputs = [Path(__file__), Path(local_ai_rubric.__file__), Path(choice_forms.__file__),
              Path(__file__).resolve().parents[1] / "tests/test_local_ai_challenge.py",
              *sorted(Path(local_ai.__file__).parent.glob("local_ai*.py"))]
    sources = {path.name: sha256_file(path) for path in inputs}
    levels, attempts = {}, []
    with offline(attempts):
        for level in args.levels:
            rows = [sample(q, local_ai_rubric.pilot_for_level(difficulty=level), shift, reverse)
                    for q, shift, reverse in cases]
            levels[level] = {
                "total": _summary(rows),
                "by_band": {b: _summary([r for r in rows if r["band"] == b]) for b in sorted({r["band"] for r in rows})},
                "by_situation": {k: _summary([r for r in rows if r["name"] == k]) for k in situations},
                "rows": rows,
            }
    result = {
        "schema_version": 1, "sources": sources, "blocked_external_attempts": len(attempts),
        "scope": "Synthetic tactical positions, each with four correlated actor/order variants. No matches.",
        "scoring": "One unweighted binary objective per position. Validity is fixture reply membership. Latency covers decide() only.",
        "situations": situations, "levels": levels,
        "uniform_reply_expected_fraction": sum(len(q.preferred) / len(q.legal) for q, _, _ in cases) / len(cases),
    }
    if args.output:
        write_json(args.output, result)
    else:
        print(json.dumps(result, indent=2))
    return int(bool(attempts) or any(v["total"]["invalid"] or v["total"]["errors"] for v in levels.values()))


if __name__ == "__main__":
    raise SystemExit(main())
