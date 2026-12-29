"""Independent arithmetic witnesses for the blind challenge. Never runs a pilot."""
from collections import Counter
from itertools import combinations
import json
import re
import unittest

from quorune.choice_forms import build_action_form
from scripts.local_ai_challenge import VARIATIONS, challenge


def features(card):
    return {k: v for part in card.get("effects", {}).values() for k, v in part.items()}


def afford(sources, spells):
    # All test prices are fixed, with only ordinary generic and colored pips.
    mana = Counter(c["produced_mana"][0] for c in sources)
    pips = Counter(pip for spell in spells for pip in re.findall(r"\{([WUBRG])\}", spell["m"]))
    return not (pips - mana) and sum(c["mv"] for c in spells) <= len(sources)


class Position:
    def __init__(self, case):
        self.case = case
        state = case.observation["state"]
        self.me = case.decision["actor"]
        self.players = state["players"]
        order = list(self.players)
        start = order.index(self.me)
        self.others = order[start + 1:] + order[:start]
        self.rival = self.others[0]
        self.combat = state["combat"]
        definitions = {d["cid"]: d for d in case.observation["defs"]}
        self.cards = {row["id"]: {**definitions[row["cid"]], **row}
                      for p in self.players.values() for zone in ("bf", "hand") for row in p.get(zone, [])}
        self.stack = [{**definitions[row["cid"]], **row} for row in state["stack"]]
        self.hand = [self.cards[c["id"]] for c in self.players[self.me]["hand"]]
        self.mana = [c for c in self.players[self.me]["bf"] if not c.get("tap") and self.cards[c["id"]].get("produced_mana")]
        self.mana = [self.cards[c["id"]] for c in self.mana]

    def expected(self, ident, reply):
        """Reconstruct the stated objective from public numbers, independent of fixture reference IDs."""
        case = self.case
        ctx = case.decision["ctx"]
        action = next(a for a in case.decision["legal_actions"] if a["id"] == ident)
        targets = reply.get("targets", {})
        target = targets.get("target_0", [None])[0]
        life = self.players[self.me]["life"]
        enemy_life = self.players[self.rival]["life"]
        top = self.stack[0] if self.stack else {}
        atk = self.combat["atk"]
        match case.name:
            case "counter_chain":
                own = self.stack[1]
                return (target == top["id"] and top["targets"] == [own["id"]]
                        and "counter_stack_target" in features(top) and own["ctl"] == self.me
                        and own["targets"] == [self.rival] and features(own)["damage"] >= enemy_life)
            case "free_rescue":
                lower = self.stack[1]
                return (top["targets"] == [lower["ctl"]] and features(top)["damage"] >= enemy_life
                        and lower["targets"] == [self.me] and features(lower)["damage"] >= life and ident == "pass")
            case "body_or_life":
                return (target == top["id"] and features(top)["damage"] >= life and top["targets"] == [self.me]
                        and "counter_stack_target" in features(self.cards[action["card"]]))
            case "last_land" | "efficient_pair":
                if ident == "pass" or target and target != self.rival:
                    return False
                first = self.cards[action["card"]]
                lands = [c for c in self.hand if c.get("produced_mana")]
                if first in lands:
                    lands = [first]
                attacks = [c for c in self.hand if {"damage", "lose_life"} & features(c).keys()]
                for pair in combinations(attacks, 2):
                    if first not in lands and first not in pair:
                        continue
                    damage = sum(sum(features(c).values()) for c in pair)
                    if damage >= enemy_life and any(afford(self.mana + extra, pair) for extra in
                                                    ([[land] for land in lands] if lands else [[]])):
                        return True
                return False
            case "unblocked":
                return (target in atk and target not in self.combat["blk"]
                        and self.cards[target]["p"] + features(self.hand[0])["modify_stats_until_end_of_turn"] >= enemy_life)
            case "last_life":
                return life - int(reply["pay"]) * ctx["life_payment"] > 0
            case "counter_tax":
                return (reply["pay"] and len(self.mana) >= ctx["cost"]["GENERIC"]
                        and features(self.stack[1])["damage"] >= enemy_life)
            case "discard_under_fire":
                keep, = [c for c in self.hand if c["id"] not in reply["cards"]]
                return ("counter_stack_target" in features(keep) and afford(self.mana, [keep])
                        and features(self.stack[1])["damage"] >= life)
            case "sacrifice_before_blocks":
                kept, = set(ctx["options"]) - set(reply["cards"])
                attacker, = atk
                return self.cards[attacker]["p"] - self.cards[kept]["q"] < life
            case "paired_damage":
                source, = targets.get("fighter", [None])
                enemy, = targets.get("recipient", [None])
                return enemy in atk and self.cards[source]["p"] >= self.cards[enemy]["q"]
            case "reach_assignment":
                damage = 0
                for ref in atk:
                    attacker = self.cards[ref]
                    guards = [self.cards[r] for r, a in reply["blocks"].items() if a == ref]
                    if not guards or "Trample" in attacker["k"]:
                        damage += max(0, attacker["p"] - sum(c["q"] for c in guards))
                return damage < life
            case "two_turn_clock":
                attackers = reply["attackers"]
                squad = [self.cards[r] for r, seat in attackers.items() if seat == self.rival]
                blocker, = self.players[self.rival]["bf"]
                # One ground blocker can stop at most its toughness from a trampler.
                saved = max((min(c["p"], blocker["q"]) if "Trample" in c["k"] else c["p"]
                             for c in squad if "Flying" not in c["k"]), default=0)
                guard = sum(c["q"] for c in self.players[self.me]["bf"] if c["id"] not in attackers)
                next_threat, = self.players[self.others[1]]["bf"]
                return sum(c["p"] for c in squad) - saved >= enemy_life and next_threat["p"] - guard < life
            case "split_lethal":
                damage = Counter()
                for ref, seat in reply["attackers"].items():
                    damage[seat] += self.cards[ref]["p"]
                return all(damage[s] >= self.players[s]["life"] for s in self.others)
            case "last_card":
                return (target == self.rival and features(self.hand[0])["draw"] > self.players[target]["lib_n"]
                        and sum(self.cards[r]["p"] for r in atk) >= life)
        raise AssertionError(case.name)


class LocalAIChallengeTests(unittest.TestCase):
    def test_objectives_match_the_public_position_and_every_equivalent_reply(self):
        for shift, reverse in VARIATIONS:
            for case in challenge(shift, reverse):
                with self.subTest(case=case.name, shift=shift, reverse=reverse):
                    position = Position(case)
                    self.assertTrue(case.held_out)
                    self.assertTrue(case.preferred)
                    self.assertLess(len(case.preferred), len(case.legal))
                    self.assertCountEqual([pair for pair in case.legal if position.expected(*pair)], case.preferred)
                    for ident, reply in case.legal:
                        target = reply.get("targets")
                        if target:
                            flat = [r for group in target.values() for r in group]
                            self.assertEqual(case.grade(ident, reply), case.grade(ident, {"targets": flat}))

    def test_controls_cover_the_quoted_options_and_payable_costs(self):
        for case in challenge():
            with self.subTest(case=case.name):
                p = Position(case)
                self.assertFalse(any("hand" in p.players[s] or "library" in p.players[s] for s in p.others))
                seen = set()
                for action in case.decision["legal_actions"]:
                    aid = action["id"]
                    self.assertNotIn(aid, seen)
                    seen.add(aid)
                    raw = dict(action)
                    form = raw.pop("form", None)
                    self.assertEqual(form, build_action_form(
                        raw, decision_kind=case.decision["kind"], context=case.decision["ctx"],
                    ))
                    answers = [reply for ident, reply in case.legal if ident == aid]
                    self.assertTrue(answers)
                    fields = [] if not form else list(form["fields"])
                    if action["action"] == "cast":
                        card = p.cards[action["card"]]
                        self.assertIn(card, p.hand)
                        self.assertTrue(afford(p.mana, [card]))
                        variant, = form["variants"]["options"]
                        self.assertTrue(all(row["cost_option"] == variant["value"] for row in answers))
                        fields.extend(variant["fields"])
                    for field in fields:
                        name = field["name"]
                        if not field["required"]:
                            continue
                        values = [a[name] for a in answers]
                        if field["control"] == "targets":
                            combos = 1
                            for group in field["schema"]["groups"]:
                                self.assertEqual((1, 1), (group["min"], group["max"]))
                                refs = group["legal_refs"]
                                combos *= len(refs)
                                self.assertEqual(set(refs), {v[group["id"]][0] for v in values})
                            self.assertEqual(combos, len(values))
                        elif field["control"] == "assignment_map":
                            domains = {r["value"]: {o["value"] for o in r["options"]} for r in field["rows"]}
                            combos = 1
                            for options in domains.values():
                                combos *= len(options) + 1
                            self.assertEqual(combos, len(values))
                            for selection in values:
                                for source, target in selection.items():
                                    self.assertIn(target, domains[source])
                        elif field["control"] == "refs":
                            self.assertEqual((1, 1), (field["minimum"], field["maximum"]))
                            self.assertCountEqual([[o["value"]] for o in field["options"]], values)
                        elif field["control"] == "boolean":
                            self.assertCountEqual(field["legal_values"], values)
                        else:
                            self.fail(f"Unchecked control {field['control']}")
                    self.assertEqual(len(answers), len({json.dumps(answer, sort_keys=True) for answer in answers}))
                self.assertEqual(seen, {ident for ident, _ in case.legal})

    def test_reordering_only_changes_the_presentation(self):
        for shift in (0, 1):
            regular, flipped = list(challenge(shift, False)), list(challenge(shift, True))
            self.assertEqual(len(regular), len({q.name for q in regular}))
            for a, b in zip(regular, flipped, strict=True):
                self.assertEqual(a.observation, b.observation)
                self.assertEqual(a.name, b.name)
                self.assertCountEqual(a.legal, b.legal)
                self.assertCountEqual(a.preferred, b.preferred)
