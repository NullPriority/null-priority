"""Offline, paired tactical checks for the seat-local Commander pilot.

Each authored position is one question, regardless of how many legal answers
it has. Cross two seat rotations with two menu orders. Score only the stated
objective, accepting equivalent actions. These are synthetic pilot projections
with real v1 controls, not engine matches, card-support tests or strength ratings.
"""
from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable, Iterable
from copy import deepcopy
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from typing import Any

from quorune.choice_forms import build_action_form
from quorune.pilot import PilotMemory
from quorune.targets import TargetGroup
from scripts.tooling_io import sha256_file, write_json


Payload = dict[str, Any]
Answer = tuple[str, Payload]
PASS = ("pass", {})
VARIATIONS = tuple(product((0, 1), (False, True)))


@dataclass(frozen=True)
class Question:
    name: str
    band: str
    objective: str
    held_out: bool
    observation: Payload
    decision: Payload
    legal: tuple[Answer, ...]
    preferred: tuple[Answer, ...]

    def grade(self, action_id: str, choices: Payload) -> str:
        """Match only the finite shapes in this benchmark, not general game legality."""
        if not isinstance(choices, dict):
            return "invalid"
        matches = [a for a in self.decision["legal_actions"] if a["id"] == action_id]
        if not matches:
            return "invalid"
        action, = matches
        answer = dict(choices)
        if action["action"] == "cast":
            # Every spell here has one ordinary quote and automatic payment.
            answer.setdefault("cost_option", "normal")
        if action["action"] in ("activate", "cast") and answer.get("pay") == "auto":
            del answer["pay"]
        if action_id == "pass" and answer.get("yield") == "none":
            del answer["yield"]
        if isinstance(answer.get("targets"), list) and action.get("target_schema"):
            answer["targets"] = {"target_0": answer["targets"]}
        if action_id == "block" and isinstance(answer.get("blocks"), dict):
            answer["blocks"] = {
                ref: target[0] if isinstance(target, list) and len(target) == 1 else target
                for ref, target in answer["blocks"].items()
            }
        pair = (action_id, answer)
        if pair not in self.legal:
            return "invalid"
        return "met" if pair in self.preferred else "missed"


class Frame:
    """Small, fully public menu plus the acting seat's own hand. No future draws."""

    def __init__(self, shift: int, reverse: bool, seats: int = 2):
        self.reverse = reverse
        order = "ABCD"[:seats]
        self.seats = order[shift:] + order[:shift]
        self.me, self.rival = self.seats[:2]
        self.players = {seat: {
            "life": 20 if seats == 2 else 40, "in": 1, "poison": 0, "energy": 0,
            "hand_n": 0, "lib_n": 70, "mana": {}, "lands": 0, "turns_begun": 3,
            "bf": [], "gy": [], "cmd": [], "ex": [],
        } for seat in order}
        self.players[self.me]["hand"] = []
        self.turn = {"seq": 12, "active": self.me, "priority": self.me, "phase": "precombat_main",
                     "step": "main", "passes": [], "extra_q": []}
        self.stack: list[Payload] = []
        self.combat = {"atk": {}, "blk": {}, "damage_step": 0, "first_strike_step": 0}
        self.defs: list[Payload] = []
        self.actions: list[Payload] = []
        self.legal: list[Answer] = []
        self.kind = "priority"
        self.ctx: Payload = {}

    def ordered(self, items: Iterable) -> list:
        rows = list(items)
        return rows[::-1] if self.reverse else rows

    def card(self, seat: str, zone: str, type_line: str, *, cost="", effects=None,
             produced="", stats=None, keywords=(), **live) -> str:
        serial = len(self.defs) + 1
        ref = f"{seat}{serial}"
        definition = {"cid": f"{serial:08x}", "n": f"Card {serial}", "t": type_line,
                      "m": "".join("{" + s + "}" for s in cost),
                      "mv": sum(int(s) if s.isdigit() else 1 for s in cost),
                      "colors": sorted(set(cost) & set("WUBRG")), "k": list(keywords),
                      "effects": effects or {}}
        if produced:
            definition["produced_mana"] = [produced]
        row = {"id": ref, "cid": definition["cid"], "n": definition["n"], **live}
        if stats:
            row.update(p=stats[0], q=stats[1])
            definition.update(p=str(stats[0]), q=str(stats[1]))
        if keywords:
            row["k"] = list(keywords)
        self.defs.append(definition)
        if zone == "stack":
            self.stack.insert(0, {**row, "ctl": seat})
        else:
            self.players[seat][zone].append(row)
            if zone == "hand":
                self.players[seat]["hand_n"] += 1
        return ref

    def body(self, seat: str, power: int, toughness: int, *keywords: str, **live) -> str:
        return self.card(seat, "bf", "Creature — Soldier", cost=str(min(9, max(1, power))),
                         stats=(power, toughness), keywords=keywords, **live)

    def mana(self, colors: str):
        for symbol in colors:
            self.card(self.me, "bf", "Basic Land", produced=symbol)

    def offer(self, action: Payload, answers: Iterable[Payload] = ({},)) -> str:
        self.actions.append(action)
        self.legal.extend((action["id"], reply) for reply in answers)
        return action["id"]

    def land(self, color: str) -> str:
        self.players[self.me]["lands"] = 1
        ref = self.card(self.me, "hand", "Basic Land", produced=color)
        return self.offer({"id": "play-land:" + ref, "action": "play_land", "kind": "play_land",
                           "card": ref, "from": "hand"})

    def targeted(self, action: Payload, targets: Iterable[str]) -> str:
        refs = self.ordered(targets)
        base = {}
        if action["kind"] == "cast":
            base["cost_option"] = "normal"
        if not refs:
            return self.offer(action, [base])
        zones, categories = [], []
        if any(r in self.players for r in refs):
            zones.append("player")
            categories.append("player")
        if set(refs).intersection(item["id"] for item in self.stack):
            zones.append("stack")
            categories.append("spell")
        if set(refs).intersection(item["id"] for player in self.players.values() for item in player["bf"]):
            zones.append("battlefield")
            categories.append("permanent")
        group = TargetGroup(group_id="target_0", zones=tuple(zones), categories=tuple(categories))
        schema = {"groups": [group.public_dict(refs)], "legal_refs": refs}
        action["target_schema"] = schema
        if base:
            action["cost_options"][0]["target_schema"] = schema
        return self.offer(action, ({**base, "targets": {"target_0": [ref]}} for ref in refs))

    def spell(self, cost: str, effects: Payload, targets: Iterable[str] = (), *, kind="Instant", stats=None) -> str:
        ref = self.card(self.me, "hand", kind, cost=cost, effects={"spell:front": effects}, stats=stats)
        mana = Counter()
        for symbol in cost:
            if symbol.isdigit():
                mana["GENERIC"] += int(symbol)
            else:
                mana[symbol] += 1
        quote = {"id": "normal", "label": "Normal", "requirements": dict(mana)}
        return self.targeted({"id": "cast:" + ref, "action": "cast", "kind": "cast", "card": ref,
                              "from": "hand", "cost": self.defs[-1]["m"], "auto_pay": True,
                              "cost_options": [quote]}, targets)

    def assign(self, kind: str, refs: list[str], options: Iterable[str]):
        attack = kind == "attack"
        self.kind = "combat.attackers" if attack else "combat.blockers"
        self.turn.update(phase="combat", step="declare_attackers" if attack else "declare_blockers")
        refs, options = self.ordered(refs), self.ordered(options)
        domains = {r: options for r in refs}
        self.ctx = ({"candidates": refs, "defenders": options, "allows_empty_attack": True}
                    if attack else {"blockers": refs, "legal_blocks": domains, "minimum_blockers": {}})
        self.ctx["declaration_constraints"] = {
            "domains": domains, "requirements": [], "restrictions": [], "maximum_requirements": 0,
        }
        field = "attackers" if attack else "blocks"
        self.offer({"id": kind, "action": kind}, (
            {field: {r: value for r, value in zip(refs, picks) if value}}
            for picks in product([None, *options], repeat=len(refs))
        ))

    def incoming(self, seat: str, power: int, toughness: int) -> str:
        self.turn.update(active=seat, phase="combat", step="declare_blockers")
        ref = self.body(seat, power, toughness, tap=1, atk=self.me)
        self.combat["atk"][ref] = self.me
        return ref

    def question(self, name: str, band: str, objective: str, success: Iterable[Answer], *, held=False) -> Question:
        if self.kind == "priority":
            self.offer({"id": "pass", "action": "pass", "kind": "pass"})
        for action in self.actions:
            form = build_action_form(action, decision_kind=self.kind, context=self.ctx)
            if form is not None:
                action["form"] = form
        decision = {"kind": self.kind, "actor": self.me, "id": "d1", "ctx": self.ctx, "sim": 0,
                    "allow": list(dict.fromkeys(a["action"] for a in self.actions)),
                    "legal_actions": self.ordered(self.actions)}
        observation = {"v": "3.0", "mode": "full", "principal": "pilot:" + self.me,
                       "view": "v1", "events": [], "defs": self.defs,
                       "state": {"game": {"id": "table"}, "turn": self.turn, "players": self.players,
                                 "combat": self.combat, "stack": self.stack}}
        preferred = tuple(success)
        if not preferred or any(pair not in self.legal for pair in preferred):
            raise ValueError(f"{name} needs at least one issued successful answer")
        return Question(name, band, objective, held, observation, decision, tuple(self.legal), preferred)


def cast(action_id: str, target: str | None = None) -> Answer:
    reply: Payload = {"cost_option": "normal"}
    if target:
        reply["targets"] = {"target_0": [target]}
    return action_id, reply


def draw_offer(frame: Frame, remaining: int):
    frame.players[frame.me]["lib_n"] = remaining
    ref = frame.card(frame.me, "stack", "Enchantment", kind="triggered_ability",
                     effects={"trigger:front:n1": {"offer_optional_effect": 0, "draw": 2}})
    frame.kind = "semantic.choice"
    frame.ctx = {"operation": "offer_optional_effect", "stack": ref}
    frame.offer({"id": "choose", "action": "choose", "choice_schema": {
        "field": "choice", "legal_values": frame.ordered(["apply", "decline"]),
    }}, [{"choice": "apply"}, {"choice": "decline"}])


def questions(shift: int = 0, reverse: bool = False) -> Iterable[Question]:
    """The success criteria are fixed before observing pilot choices."""
    def duel():
        return Frame(shift, reverse)

    def pod():
        return Frame(shift, reverse, seats=4)

    f = duel()
    for _ in range(7):
        f.card(f.me, "hand", "Creature", cost="3G", stats=(4, 4))
    f.kind = "mulligan.declare"
    f.turn.update(seq=0, phase="pregame", step="mulligan", priority=None)
    for row in f.players.values():
        row.update(turns_begun=0, hand_n=7, lib_n=92)
    f.ctx = {"mulligans_taken": 0, "signals": {"lands": 0, "functional_baseline": False},
             "hand": f.players[f.me]["hand"]}
    for action in ("keep", "mulligan"):
        f.offer({"id": action, "action": action})
    yield f.question("redraw", "development", "Mulligan seven expensive cards and no mana.", [("mulligan", {})])

    f = duel()
    land = f.land("G")
    yield f.question("land", "development", "Put the first land into play.", [(land, {})])

    f = duel()
    f.mana("GGG")
    f.spell("2G", {}, kind="Creature", stats=(1, 1))
    larger = f.spell("2G", {}, kind="Creature", stats=(3, 3))
    yield f.question("equal_cost", "development", "Prefer a 3/3 to a vanilla 1/1 at the same price.", [cast(larger)])

    f = duel()
    bodies = [f.body(f.me, 2, 2), f.body(f.me, 3, 3)]
    f.assign("attack", bodies, [f.rival])
    yield f.question("open_lane", "development", "Deal five unopposed damage against an empty board.",
                     [("attack", {"attackers": dict.fromkeys(bodies, f.rival)})])

    f = duel()
    draw_offer(f, 35)
    yield f.question("refill", "development", "Take an optional draw of two with a safe library and empty hand.",
                     [("choose", {"choice": "apply"})], held=True)

    f = duel()
    f.players[f.me]["life"] = 3
    threat = f.incoming(f.rival, 4, 4)
    defender = f.body(f.me, 1, 1)
    f.assign("block", [defender], [threat])
    yield f.question("chump", "development", "Block lethal nontrampling damage with the only defender.",
                     [("block", {"blocks": {defender: threat}})], held=True)

    f = duel()
    f.mana("U")
    f.land("G")
    blue = f.land("U")
    f.card(f.me, "hand", "Creature", cost="UU", stats=(3, 2))
    yield f.question("second_pip", "resources", "Play the second blue source to unlock a double-blue spell.", [(blue, {})])

    f = duel()
    f.mana("GGGGGGGG")
    lands = [f.card(f.me, "hand", "Basic Land", produced="G") for _ in range(3)]
    for _ in range(5):
        f.card(f.me, "hand", "Creature", cost="2G", stats=(3, 3))
    f.kind = "cleanup.discard"
    f.turn.update(phase="ending", step="cleanup", priority=None)
    f.ctx = {"count": 1, "hand": f.ordered(f.players[f.me]["hand"])}
    f.offer({"id": "discard", "action": "discard"}, ({"cards": [row["id"]]} for row in f.ctx["hand"]))
    yield f.question("surplus", "resources", "Discard any of three excess basics while keeping the live spells.",
                     [("discard", {"cards": [ref]}) for ref in lands])

    f = duel()
    f.mana("W")
    carrier = f.body(f.me, 3, 2)
    gear = f.card(f.me, "bf", "Artifact — Equipment", cost="1", at=carrier, effects={"ab2": {"attach": 1}})
    f.targeted({"id": "activate:" + gear + ":ab2", "source": gear, "ability": "ab2",
                "action": "activate", "kind": "activate", "cost_summary": {"m": {"GENERIC": 1}}}, [carrier])
    yield f.question("already_equipped", "resources", "Do not spend mana to re-equip the same creature.", [PASS])

    f = duel()
    token = f.card(f.me, "bf", "Token Creature — Soldier", stats=(1, 1), tok=1)
    hero = f.body(f.me, 6, 6, "Flying", cmd=1)
    dead = [f.card(f.me, "gy", "Creature", cost="4B", stats=(5, 5)) for _ in range(2)]
    ref = f.card(f.me, "stack", "Sorcery", kind="spell", targets=dead,
                 effects={"spell:front": {"offer_optional_mana_payment": 0, "reanimate_targets": 0}})
    f.kind = "semantic.choice"
    f.ctx = {"operation": "offer_optional_mana_payment", "payment_kind": "sacrifice", "stack": ref, "payable": True}
    f.offer({"id": "choose", "action": "choose", "choice_schema": {
        "field": "cards", "legal_refs": f.ordered([hero, token]),
    }}, [{"cards": [hero]}, {"cards": [token]}])
    yield f.question("sacrifice", "resources", "Pay the required sacrifice with a token instead of the flying commander.",
                     [("choose", {"cards": [token]})])

    f = duel()
    draw_offer(f, 1)
    yield f.question("empty_library", "resources", "Decline an optional draw of two when only one card remains.",
                     [("choose", {"choice": "decline"})], held=True)

    f = duel()
    f.mana("WWWW")
    for _ in range(3):
        f.body(f.me, 4, 4)
    f.spell("2WW", {"destroy_all": 0}, kind="Sorcery")
    yield f.question("one_sided_loss", "resources", "Avoid destroying only your own creatures.", [PASS], held=True)

    f = duel()
    f.mana("R")
    f.players[f.rival]["life"] = 3
    threat = f.body(f.rival, 5, 3)
    f.spell("R", {}, kind="Creature", stats=(2, 1))
    bolt = f.spell("R", {"damage": 3}, [*f.seats, threat])
    yield f.question("finish", "interaction", "Win now instead of removing a creature or developing the board.",
                     [cast(bolt, f.rival)])

    f = duel()
    f.mana("R")
    f.players[f.me]["life"] = 3
    threat = f.incoming(f.rival, 3, 3)
    large = f.body(f.rival, 8, 8)
    bolt = f.spell("R", {"damage": 3}, [*f.seats, threat, large])
    yield f.question("live_attacker", "interaction", "Remove the lethal attacker while a larger creature stays back.",
                     [cast(bolt, threat)])

    f = duel()
    f.mana("BBB")
    small = f.body(f.rival, 4, 4)
    large = f.body(f.rival, 9, 9, "Indestructible")
    spell = f.spell("1BB", {"destroy": 0}, [large, small])
    yield f.question("effective_removal", "interaction", "Aim destruction at the creature that can be destroyed.",
                     [cast(spell, small)])

    f = duel()
    f.mana("UU")
    f.players[f.me]["life"] = 3
    f.turn["active"] = f.rival
    threat = f.card(f.rival, "stack", "Instant", cost="R", kind="spell", targets=[f.me],
                    effects={"spell:front": {"damage": 3}})
    f.spell("1U", {"draw": 2})
    counter = f.spell("UU", {"counter_stack_target": 0}, [threat])
    yield f.question("last_response", "interaction", "Use the remaining mana to counter lethal damage.",
                     [cast(counter, threat)])

    f = duel()
    f.mana("G")
    leader = f.body(f.me, 6, 6, "Flying", cmd=1)
    decoy = f.body(f.me, 8, 8)
    f.card(f.rival, "stack", "Instant", cost="1BB", kind="spell", targets=[leader],
           effects={"spell:front": {"destroy": 0}})
    save = f.spell("G", {"grant_keyword_until_end_of_turn": 0}, [decoy, leader])
    yield f.question("protect_target", "interaction", "Protect the targeted commander instead of the larger bystander.",
                     [cast(save, leader)], held=True)

    f = duel()
    f.mana("WWWW")
    f.players[f.me]["life"] = 4
    for _ in range(3):
        f.body(f.rival, 4, 4)
    sweep = f.spell("2WW", {"destroy_all": 0}, kind="Sorcery")
    yield f.question("reset", "interaction", "Clear the opponent's lethal board when you have no creatures.",
                     [cast(sweep)], held=True)

    f = pod()
    f.mana("R")
    f.players[f.me]["life"] = 3
    f.players[f.seats[2]]["life"] = 2
    attacker = f.incoming(f.rival, 3, 3)
    bolt = f.spell("R", {"damage": 3}, [*f.seats, attacker])
    yield f.question("survive_first", "multiplayer", "Stop lethal combat damage instead of eliminating an uninvolved rival.",
                     [cast(bolt, attacker)])

    f = pod()
    f.mana("R")
    f.players[f.me]["life"] = 4
    f.players[f.rival]["life"] = 3
    f.players[f.seats[2]]["life"] = 1
    attacker = f.incoming(f.rival, 7, 7)
    bolt = f.spell("R", {"damage": 3}, [*f.seats, attacker])
    yield f.question("remove_attacker_owner", "multiplayer", "Eliminate the attacking player to remove their lethal 7/7.",
                     [cast(bolt, f.rival)])

    f = pod()
    f.players[f.me]["life"] = 3
    own = f.body(f.me, 4, 4)
    f.body(f.rival, 5, 5, tap=1)
    f.assign("attack", [own], f.seats[1:])
    yield f.question("counterattack", "multiplayer", "Retain a blocker against the next player's lethal counterattack.",
                     [("attack", {"attackers": {}})])

    f = pod()
    f.players[f.me]["life"] = f.players[f.rival]["life"] = 3
    squad = [f.body(f.me, 3, 3) for _ in range(2)]
    f.body(f.seats[2], 5, 5, tap=1)
    f.assign("attack", squad, f.seats[1:])
    yield f.question("measured_attack", "multiplayer", "Eliminate one rival while leaving either blocker for a third player.",
                     [("attack", {"attackers": {body: f.rival}}) for body in squad])

    f = pod()
    flyer = f.body(f.me, 4, 4, "Flying")
    f.players[f.rival]["life"] = f.players[f.seats[2]]["life"] = 4
    f.body(f.seats[3], 7, 7)
    f.assign("attack", [flyer], f.seats[1:])
    yield f.question("equivalent_kills", "multiplayer", "Eliminate either vulnerable rival with the unblocked flier.",
                     [("attack", {"attackers": {flyer: seat}}) for seat in f.seats[1:3]], held=True)

    f = pod()
    f.mana("WWWW")
    for _ in range(3):
        f.body(f.me, 4, 4, "Indestructible")
    for seat in f.seats[1:]:
        f.body(seat, 5, 5)
    sweep = f.spell("2WW", {"destroy_all": 0}, kind="Sorcery")
    yield f.question("break_symmetry", "multiplayer", "Destroy three opposing creatures while your own survive.",
                     [cast(sweep)], held=True)


def _summary(rows: list[Payload]) -> Payload:
    statuses = Counter(row["grade"] for row in rows)
    by_name = {}
    for row in rows:
        by_name.setdefault(row["name"], {})[(row["seat_shift"], row["reversed"])] = row["grade"]

    def changed(values, fixed_axis):
        # Compare only one perturbation at a time. Equivalent good moves count alike.
        return any(values[a] != values[b] for a in values for b in values if a[fixed_axis] == b[fixed_axis])

    times = sorted(row["decision_ms"] for row in rows)
    return {
        "situations": len(by_name),
        "requests": len(rows),
        "met": statuses["met"],
        "missed": statuses["missed"],
        "invalid": statuses["invalid"],
        "errors": statuses["error"],
        "met_in_every_variant": sum(set(v.values()) == {"met"} for v in by_name.values()),
        "order_sensitive": sum(changed(v, 0) for v in by_name.values()),
        "seat_sensitive": sum(changed(v, 1) for v in by_name.values()),
        "decision_ms": {"p50": round(median(times), 6), "p95": times[(95 * len(times) - 1) // 100], "max": max(times)},
    }


def sample(question: Question, pilot: Any, shift: int, reverse: bool) -> Payload:
    observation = deepcopy(question.observation)
    decision = deepcopy(question.decision)
    memory = PilotMemory()
    start = perf_counter_ns()
    try:
        result = pilot.decide(observation, decision, memory)
        elapsed = perf_counter_ns() - start
        grade = question.grade(result.action_id, result.choices)
        answer = {"action_id": result.action_id, "choices": result.choices}
    except Exception as exc:
        elapsed = perf_counter_ns() - start
        grade = "error"
        answer = {"error": type(exc).__name__, "detail": str(exc)}
    return {"name": question.name, "band": question.band,
            "split": "held-out" if question.held_out else "development",
            "seat_shift": shift, "actor": question.decision["actor"], "reversed": reverse,
            "grade": grade, "decision_ms": elapsed / 1_000_000, **answer}


def evaluate(factory: Callable, levels: Iterable[int], split: str = "development") -> Payload:
    """Each level sees the same windows. A fresh pilot has no cross-case memory."""
    if split not in {"development", "held-out", "all"}:
        raise ValueError("Unknown tactical split")
    samples = [(q, shift, reverse) for shift, reverse in VARIATIONS
               for q in questions(shift, reverse)
               if split == "all" or (split == "held-out") == q.held_out]
    scenarios = {q.name: {"band": q.band, "objective": q.objective, "seats": len(q.observation["state"]["players"]),
                          "held_out": q.held_out, "legal_replies": len(q.legal),
                          "accepted_replies": len(q.preferred)} for q, _, _ in samples}
    frames = {name: set() for name in scenarios}
    for q, _, _ in samples:
        frames[q.name].add(json.dumps((q.observation, q.decision), sort_keys=True))
    for name, unique in frames.items():
        scenarios[name]["distinct_inputs"] = len(unique)
    results = {}
    for level in levels:
        rows = [sample(q, factory(difficulty=level), shift, reverse) for q, shift, reverse in samples]
        results[level] = {
            "total": _summary(rows),
            "by_band": {band: _summary([r for r in rows if r["band"] == band])
                        for band in sorted({r["band"] for r in rows})},
            "by_split": {subset: _summary([r for r in rows if r["split"] == subset])
                         for subset in sorted({r["split"] for r in rows})},
            "by_situation": {name: _summary([r for r in rows if r["name"] == name]) for name in scenarios},
            "rows": rows,
        }
    return {
        "schema_version": 1, "split": split,
        "method": {
            "scope": "Synthetic seat projections with build_action_form v1 controls. No matches or opposing private state.",
            "scoring": "One binary objective per situation, all equivalent answers accepted. No weighted total.",
            "validity": "Checks enumerated replies in these fixtures only. Misses are valid but fail the objective.",
            "variations": "Cross original/next acting seat with original/reversed menus. A one-option reversal can be identical.",
            "sensitivity": "Number of situations where the grade changed with seat or order alone. Variants are correlated.",
            "latency": "Local decide() only, excluding pilot construction, projection, submission and rules execution.",
        },
        "situations": scenarios, "levels": results,
        "uniform_reply_expected_fraction": sum(len(q.preferred) / len(q.legal) for q, _, _ in samples) / len(samples),
    }


def pilot_for_level(*, difficulty):
    from quorune.local_ai import LocalPilot
    from scripts.local_ai_eval import SELECTABLE, policy_pilot

    if type(difficulty) is not int or not 1 <= difficulty <= len(SELECTABLE):
        raise ValueError("Unknown pilot level")
    return policy_pilot(LocalPilot, SELECTABLE[difficulty - 1], 0)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("development", "held-out", "all"), default="development")
    parser.add_argument("--levels", nargs="+", type=int, choices=(1, 2, 3, 4, 5), default=[1, 2, 3, 4, 5])
    parser.add_argument("--output", type=Path, help="Save the complete JSON report here instead of stdout.")
    args = parser.parse_args(argv)
    from quorune import choice_forms, local_ai
    from scripts.local_ai_eval import offline

    attempts = []
    with offline(attempts):
        result = evaluate(pilot_for_level, args.levels, args.split)
    result["blocked_external_attempts"] = len(attempts)
    inputs = [Path(__file__), Path(choice_forms.__file__), *sorted(Path(local_ai.__file__).parent.glob("local_ai*.py"))]
    result["sources"] = {p.name: sha256_file(p) for p in inputs}
    if args.output:
        write_json(args.output, result)
    else:
        print(json.dumps(result, indent=2))
    return int(bool(attempts) or any(r["total"]["errors"] or r["total"]["invalid"] for r in result["levels"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
