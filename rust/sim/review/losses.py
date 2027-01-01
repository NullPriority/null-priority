"""Audit actor-visible choices across paired four-seat trials.

Run with one flat trace folder containing a00.jsonl, b00.jsonl etc., two
corresponding bench logs and the independently prepared roster cases.
An example from the worktree root is

    .venv/Scripts/python.exe -B rust/sim/review/losses.py target/v8/baseline \
        target/trials/final-a.jsonl target/trials/final-b.jsonl \
        target/roster-cases.json target/v8/audit

The score is a *local tactical screen*, never a human grade, causal attribution,
win probability or training label. It uses only the current actor's issued
options, public player information and printed benchmark facts. It ignores
policy scores, shadow estimates, outcomes and the contents of later rows.
Repeated offers in adjacent priority windows are not independent mistakes.
Use the trace and index to reproduce any hypothesis in the real engine.

0  Self-harm by printed arithmetic, such as drawing beyond an empty library.
1  Review an apparent lethal line from the issued attack or block options.
   A visible opposing creature matching our life total could be burned instead
   of a distant player, or available direct lethal was passed over.
2  Inspect a nonlethal hit instead of removal, or redundant equipment.
3  Satisfies a narrow objective such as developing a land, refilling within
   library capacity or removing a dangerous opposing creature.
4  Reaches a visible opponent's life total at printed damage or in open lanes.
Blank  Abstain where cost, target, threat, stack or private context is missing.
No alternative here is a guarantee of resolution. In particular, hidden
responses, toughness modifiers, prevention and bonus damage may change outcomes.
Keep these outputs private. They combine the choices of multiple seats.
"""
import argparse
import csv
import hashlib
import json
import math
import sys
from statistics import median
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

if __package__:
    from .aliases import deck_aliases
    from .review import cell
    from .trial import read_trial, require
else:
    from aliases import deck_aliases
    from review import cell
    from trial import read_trial, require
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pairs

BASELINE = "bounded-combat-v7"


class Finding(NamedTuple):
    score: int | None
    reason: str
    evidence: str = ""
    option: int | None = None


def targets(offer):
    return next((s for s in offer["slots"] if s["id"] == "target_0"), None)


def target_seat(option):
    target = option["value"].get("target", {})
    return target.get("seat") if target.get("kind") == "player" else None


def damage(actor, players, slot, amount):
    if slot is None or len(slot["selected"]) != 1 or not amount:
        return Finding(None, "target_unresolved")
    chosen = slot["selected"][0]
    options = slot["options"]
    position = next((i for i, v in enumerate(options) if v["value"] == chosen["value"]), None)
    require(position is not None, "burn target not offered")
    # Read facts from the issued actor domain. Selected copies are not authority.
    chosen = options[position]
    seat = target_seat(chosen)
    if seat == actor or chosen.get("controller") == actor:
        return Finding(0, "friendly_damage_review", f"base={amount}")
    if seat is not None and 0 < players[seat]["life"] <= amount:
        return Finding(4, "base_lethal", f"base={amount} player={seat} life={players[seat]['life']}")
    for i, option in enumerate(options):
        other = target_seat(option)
        if other is not None and other != actor and 0 < players[other]["life"] <= amount:
            return Finding(1, "possible_finish", f"base={amount} player={other} life={players[other]['life']}", i)
    if seat is None:
        if 0 < (chosen.get("toughness") or 0) <= amount and chosen.get("controller") in players:
            return Finding(3, "base_removal", f"base={amount} toughness={chosen['toughness']}")
        return Finding(None, "damage_context")
    life, enemy = players[actor]["life"], players[seat]["life"]
    # Allow a cushion for visible sources that can add another two damage.
    # This is a screen, not a proof that a precise modifier is active.
    bodies = [(i, obj) for i, obj in enumerate(options)
              if obj.get("controller") in players and obj["controller"] != actor
              and not players[obj["controller"]]["eliminated"]
              and (obj.get("power") or 0) >= 3 and 0 < (obj.get("toughness") or 0) <= amount]
    evidence = f"base={amount} player={seat} life={enemy} actor_life={life}"
    if enemy <= amount + 2:
        return Finding(None, "bonus_damage_boundary", evidence)
    if not bodies:
        return Finding(None, "player_pressure", evidence)
    i, body = max(bodies, key=lambda pair: pair[1]["power"])
    reason = f"{evidence} alternative={body['name']} {body['power']}/{body['toughness']}"
    if 0 < life <= body["power"]:
        return Finding(1, "survival_review", reason, i)
    return Finding(2, "removal_review", reason, i)


def ref(obj):
    if isinstance(obj, dict) and "id" in obj and "incarnation" in obj:
        return f"{obj['id']}:{obj['incarnation']}"
    return None


def aimed_at(option):
    return ref(option.get("value", {}).get("target", {}).get("object"))


def creatures(board):
    return [c for c in board if "creature" in c["types"]]


def hits(creature):
    power = max(0, creature["power"] or 0)
    return power * (2 if "double_strike" in creature["keywords"] else 1)


def open_lane(attacker, defenders):
    # Treat uncertain blocks as available. Only classify obvious evasion
    # from untapped public creatures in this pod.
    can_block = [body for body in defenders if not body["tapped"]]
    if "flying" in attacker["keywords"]:
        can_block = [body for body in can_block if {"flying", "reach"}.intersection(body["keywords"])]
    return len(can_block) < (2 if "menace" in attacker["keywords"] else 1)


def attack_screen(actor, players, boards, offer):
    actual, possible = Counter(), Counter()
    attackers = {ref(c["object"]): c for c in creatures(boards[actor])}
    drains = set()
    for slot in offer["slots"]:
        attacker = attackers.get(slot["id"])
        if not attacker or slot["max"] != 1 or "infect" in attacker["keywords"]:
            return Finding(None, "special_attack")
        recipients = {target_seat(o) for o in slot["options"]} - {None, actor}
        chosen = {target_seat(o) for o in slot["selected"]}
        if chosen and "vigilance" not in attacker["keywords"]:
            drains.add(slot["id"])
        for seat in recipients:
            if not players[seat]["eliminated"] and open_lane(attacker, creatures(boards[seat])):
                possible[seat] += hits(attacker)
                if seat in chosen:
                    actual[seat] += hits(attacker)
    for candidate, label, score in [
        (actual, "visible_open_finish", 4), (possible, "concentration_review", 1)
    ]:
        for seat, amount in sorted(candidate.items()):
            life = players[seat]["life"]
            if 0 < life <= amount:
                return Finding(score, label, f"opponent={seat} life={life} "
                               f"open_assigned={actual[seat]} open_possible={possible[seat]}")
    reserves = [c for key, c in attackers.items() if not c["tapped"] and key not in drains]
    if drains and not reserves and players[actor]["life"] > 0:
        for seat, board in boards.items():
            if seat == actor or players[seat]["eliminated"]:
                continue
            risk = sum(hits(body) for body in creatures(board) if "defender" not in body["keywords"])
            if risk >= players[actor]["life"]:
                # No defense remains. The next attack, turn order, attack taxes
                # and whether the opponent wants to attack us are all uncertain.
                return Finding(None, "no_reserve_review", f"actor_life={players[actor]['life']} "
                               f"opponent={seat} visible_power={risk}")
    return Finding(None, "attack_context")


def block_screen(actor, players, boards, offer, position):
    creatures_by_ref = {ref(c["object"]): c for pile in boards.values() for c in creatures(pile)}
    incoming = {}
    for attack in position["attacks"]:
        if attack["defender"] != actor or attack.get("permanent") is not None:
            continue
        key = ref(attack["attacker"])
        if key not in creatures_by_ref:
            return Finding(None, "unknown_attacker")
        body = creatures_by_ref[key]
        if {"infect", "trample", "toxic"}.intersection(body["keywords"]):
            return Finding(None, "special_damage")
        incoming[key] = hits(body)
    life = players[actor]["life"]
    full = sum(incoming.values())
    if not 0 < life <= full:
        return Finding(None, "block_context")
    blocked = {aimed_at(v) for s in offer["slots"] for v in s["selected"]}
    through = sum(amount for key, amount in incoming.items() if key not in blocked)
    reason = f"actor_life={life} incoming={full} through={through}"
    if through < life:
        return Finding(3, "intercepted_apparent_lethal", reason)
    # Review an unassigned blocker only where adding one ordinary block
    # could change the life-total outcome on the visible board.
    for index, slot in enumerate(offer["slots"]):
        if slot["selected"] or slot["max"] != 1:
            continue
        for option in slot["options"]:
            key = aimed_at(option)
            if key in incoming and key not in blocked and through - incoming[key] < life:
                if "menace" not in creatures_by_ref[key]["keywords"]:
                    return Finding(1, "unblocked_lethal_review", f"{reason} blocker_slot={index}")
    return Finding(None, "other_defense_needed", reason)


def development_screen(actor, step, review, offer, facts):
    """Rate a narrow immediate board or tempo objective, never a projected win."""
    if review.get("stack_depth") != 0 or review.get("active") != actor:
        return None
    seat = next(p for p in review["position"]["players"] if p["seat"] == actor)
    board = {ref(c["object"]): c for c in seat["battlefield"]}
    kind = offer["action"]["kind"]
    if kind == "cast" and step in {"PrecombatMain", "PostcombatMain"}:
        source = ref(offer["action"].get("source"))
        own = [*seat["hand"], *seat.get("command", [])]
        body = next((c for c in creatures(own) if ref(c["object"]) == source), None)
        if body and body.get("name") and not body.get("face_down") and body.get("toughness"):
            if body["toughness"] > 0 and (hits(body) > 0 or "defender" in body["keywords"]):
                return Finding(3, "deploy_body", "visible creature with positive toughness")
    if kind == "activate" and facts.get(offer["source_name"], {}).get("type") == "equip":
        gear = board.get(ref(offer["action"].get("source")))
        target = targets(offer)
        if gear and target and len(target["selected"]) == 1:
            bearer = board.get(aimed_at(target["selected"][0]))
            if bearer and not bearer["tapped"] and not gear.get("attached_to"):
                new = set(facts[offer["source_name"]].get("keywords", ())) - set(bearer["keywords"])
                if new and hits(bearer):
                    return Finding(3, "equip_new_ability", "new=" + ",".join(sorted(new)))
    if kind != "pass" or step != "PrecombatMain":
        return None
    # Count an opening for offensive haste only if a distinct, legally
    # offered creature currently has an unobstructed line. This tags a
    # review opportunity; priority can still return before declaration.
    opponents = [p for p in review["players"] if p["seat"] != actor and not p["eliminated"]]
    boards = {p["seat"]: creatures(p["battlefield"]) for p in review["position"]["players"]}
    for i, other in enumerate(review["offers"]):
        spec = facts.get(other.get("source_name"), {})
        slot = targets(other)
        if not slot or "haste" not in spec.get("keywords", ()):
            continue
        route = other["action"]["kind"]
        if spec["type"] == "equip" and route == "activate":
            equipment = board.get(ref(other["action"].get("source")))
            if not equipment or equipment.get("attached_to"):
                continue
        elif spec["type"] == "trick" and route == "cast" and spec.get("count"):
            if next(p["library"] for p in review["players"] if p["seat"] == actor) <= spec["count"]:
                continue
        else:
            continue
        for j, option in enumerate(slot["options"]):
            c = board.get(aimed_at(option))
            if (not c or c["tapped"] or c.get("held_since_start", True)
                    or "creature" not in c["types"] or hits(c) <= 0
                    or {"defender", "haste"}.intersection(c["keywords"])):
                continue
            if any(open_lane(c, boards[p["seat"]]) for p in opponents):
                return Finding(2, "haste_window_review", f"offer={i} visible_power={hits(c)}", j)
    return None


def position_screen(actor, step, review, offer, card):
    position = review["position"]
    players = {p["seat"]: p for p in review["players"]}
    by_seat = {p["seat"]: p for p in position["players"]}
    require(by_seat.keys() == players.keys() and len(position["players"]) == len(players),
            "invalid position seats")
    require(not any(p["hand"] for i, p in by_seat.items() if i != actor), "foreign hand in position")
    kind = offer["action"]["kind"]
    if kind in {"keep", "mulligan"}:
        hand = by_seat[actor]["hand"]
        if len(hand) != 7 or any(not c["name"] or not c["types"] for c in hand):
            return Finding(None, "opening_context")
        lands = sum("land" in c["types"] for c in hand)
        normal = 2 <= lands <= 5
        if normal and kind == "keep":
            return Finding(3, "opening_land_band", f"lands={lands}")
        if not normal and kind == "mulligan":
            return Finding(3, "redraw_skew", f"lands={lands}")
        return Finding(None, "opening_cost_review", f"lands={lands}")
    if kind in {"declare_attackers", "declare_blockers"}:
        boards = {seat: p["battlefield"] for seat, p in by_seat.items()}
        if any(body["face_down"] or not body["name"] for board in boards.values() for body in board):
            return Finding(None, "incomplete_board")
        if kind == "declare_attackers":
            return attack_screen(actor, players, boards, offer)
        return block_screen(actor, players, boards, offer, position)
    if kind == "cast" and card.get("type") == "trick" and card.get("count") == 1:
        if players[actor]["library"] < 1:
            return Finding(0, "draw_out_risk", "cantrip with empty library")
        slot = targets(offer)
        if slot and len(slot["selected"]) == 1:
            aimed = aimed_at(slot["selected"][0])
            for body in creatures(by_seat[actor]["battlefield"]):
                if ref(body["object"]) == aimed:
                    fresh = not body["held_since_start"] and "haste" not in body["keywords"]
                    ready = not body["tapped"] and "defender" not in body["keywords"]
                    before_combat = step in {"PrecombatMain", "BeginningCombat"}
                    if fresh and ready and hits(body) and before_combat and review["active"] == actor:
                        return Finding(3, "haste_before_attack", f"visible_power={body['power']}")
                    return Finding(3, "cycles_in_hand", "friendly target and a card in library")
    if kind == "activate" and card.get("type") == "equip":
        own = {ref(c["object"]): c for c in by_seat[actor]["battlefield"]}
        gear = own.get(ref(offer["action"].get("source")))
        slot = targets(offer)
        if not slot or len(slot["selected"]) != 1 or not gear:
            return None
        target = aimed_at(slot["selected"][0])
        if target in own and ref(gear.get("attached_to")) == target:
            return Finding(2, "same_bearer_review")
        if target in own and card.get("keywords") and set(card["keywords"]) <= set(own[target]["keywords"]):
            # Equipment cases use a 1/5 vanilla carrier. No stat change.
            if card.get("power") == 1 and card.get("toughness") == 5:
                return Finding(2, "redundant_keywords_review")
    return None


def objective(actor, step, review, chosen_index, facts):
    """The sole scoring boundary. Input deliberately omits the trial header."""
    players = {p["seat"]: p for p in review["players"]}
    me = players[actor]
    offer = review["offers"][chosen_index]
    kind = offer["action"]["kind"]
    name = offer["source_name"]
    card = facts.get(name, {})
    if "position" in review:
        detail = position_screen(actor, step, review, offer, card)
        if detail is not None:
            return detail
        tempo = development_screen(actor, step, review, offer, facts)
        if tempo is not None:
            return tempo
    if kind == "play_land":
        return Finding(3, "land_development")
    if kind == "cast":
        if card.get("type") == "burn":
            return damage(actor, players, targets(offer), card["count"])
        if card.get("type") == "draw":
            count = card["count"]
            safe = count <= me["library"]
            return Finding(3 if safe else 0, "refill" if safe else "draw_out_risk",
                           f"draw={count} library={me['library']}")
        if card.get("type") == "tokens":
            return Finding(3, "add_creatures", f"printed_count={card['count']}")
        if card.get("type") == "counter" and review["stack_top"]:
            return Finding(None, "inspect_stack_timing")
        if card.get("type") == "trick":
            return Finding(None, "inspect_combat_timing")
    if kind == "pass" and review["active"] == actor and not review["stack_depth"]:
        if step == "PrecombatMain":
            for other in review["offers"]:
                if other["action"]["kind"] == "play_land":
                    return Finding(None, "land_held")
    if kind == "pass":
        alternatives = {o["action"]["kind"] for o in review["offers"]} - {"pass", "concede"}
        if not alternatives:
            return Finding(None, "pass_only")
        return Finding(None, "pass")
    return Finding(None, "context_required")


def cues(row, facts):
    """Queue flags, independent of any numeric objective or outcome."""
    review = row["review"]
    actor = row["actor"]
    policy = row["policy_trace"]
    action = row["offer_kinds"][row["chosen_index"]]
    flags = set()
    if action == "Pass" and review["active"] == actor and not review["stack_depth"]:
        for o, p in zip(review["offers"], policy["offers"]):
            if p["status"] != "excluded":
                continue
            card = facts.get(o["source_name"], {})
            slot = targets(o)
            if not slot or not any(v.get("controller") == actor for v in slot["options"]):
                continue
            if card.get("type") == "equip" and o["action"]["kind"] == "activate":
                flags.add("equipment_not_scored")
            if (card.get("type") == "trick" and card.get("count", 0)
                    and row["step"] == "PrecombatMain"):
                flags.add("cantrip_not_scored")
    if any(o["status"] == "unselectable" for o in policy["offers"]):
        flags.add("selection_fallback")
    if any(d["selected"] and d["reason"] == "unfavorable_block" for d in policy["details"]):
        flags.add("bad_exchange_estimate")
    if action == "DeclareAttackers":
        lanes = {target_seat(v) for slot in review["offers"][row["chosen_index"]]["slots"]
                 for v in slot["selected"] if target_seat(v) is not None}
        if len(lanes) > 1:
            flags.add("split_attack")
    return flags


def project(row, facts):
    require("review" in row, "missing pre-command actor context")
    c, actor, review = row["chosen_index"], row["actor"], row["review"]
    assessment = objective(actor, row["step"], review, c, facts)
    policy = row["policy_trace"]["offers"][c]
    return dict(index=row["index"], revision=row["revision"], decision_id=row["decision_id"],
                position="position" in review,
                turn=row["turn"], step=cell(row["step"]), actor=actor, selected=row["offer_kinds"][c],
                offer=c, source=cell(review["offers"][c]["source_name"]),
                score=assessment.score, reason=assessment.reason, evidence=cell(assessment.evidence),
                alternative_option=assessment.option, flags="|".join(sorted(cues(row, facts))),
                policy_reason=cell(policy["reason"]), policy_score=policy["score"],
                policy_rank=policy["rank"], shadow_gap=max(row["shadow_logits"]) - row["shadow_logits"][c])


def schedule(a, b, policy):
    headers, rows = [], {}
    for tag, source in (("a", a), ("b", b)):
        with source.open(encoding="utf-8-sig") as stream:
            h = pairs.header(stream)
            headers.append(h)
            counts = Counter()
            for index in range(h["games"]):
                row, _ = pairs.read_game(stream, h, index, counts)
                require(row["stop"] == "terminal" and isinstance(row["outcome"], dict),
                        "loss audit requires completed decisive schedules")
                require(all(type(row[k]) in (float, int) and math.isfinite(row[k]) and row[k] >= 0
                            for k in ("game_ms", "creation_ms", "execution_ms"))
                        and math.isclose(row["game_ms"], row["creation_ms"] + row["execution_ms"],
                                         abs_tol=1e-6), "inconsistent game timing")
                rows[f"{tag}{index:02}"] = row
            pairs.check_summary(stream, h, counts)
    require(pairs.pairing(*headers, policy)[0] == "two_vs_two", "expected an inverse crossover")
    return headers[0], rows


def match(trace, row, h):
    for source, keys in ((row, ("seed", "first", "decks", "budget", "policies")),
                         (h, ("profile", "catalog", "schema", "provenance"))):
        require(all(pairs.same(trace.header[k], source[k]) for k in keys), "trial identity mismatch")
    require(trace.header["format"] == 2 and trace.result["outcome"] == row["outcome"]
            and trace.result["decisions"] == row["decisions"]
            and trace.result["stop"] == "terminal" and trace.result["replay_verified"]
            and trace.rows[-1]["turn"] == row["turns"], "terminal result or length mismatch")

def summarize(rows):
    reasons = Counter(r["reason"] for r in rows)
    flags = Counter(key for r in rows for key in r["flags"].split("|") if key)
    return dict(
        decisions=len(rows), actions=dict(Counter(r["selected"] for r in rows)),
        excluding_pass_only=sum(r["reason"] != "pass_only" for r in rows),
        active=sum(r["selected"] != "Pass" for r in rows),
        scores=dict(Counter(str(r["score"]) if r["score"] is not None else "abstain" for r in rows)),
        reasons=dict(reasons), cues=dict(flags),
        shadow_disagreements=sum(r["shadow_gap"] > 0 for r in rows),
    )


def group_stats(seats):
    summary = summarize([r for rows in seats for r in rows])
    # A pilot may see an unchanged offer again whenever priority returns.
    # Supply a second denominator for each cue to avoid repeatedly counting it.
    keys = summary["cues"]
    summary["cue_seat_games"] = {
        key: sum(any(key in row["flags"].split("|") for row in rows) for rows in seats)
        for key in keys
    }
    summary["cue_seat_turns"] = {
        key: sum(len({r["turn"] for r in rows if key in r["flags"].split("|")}) for rows in seats)
        for key in keys
    }
    return dict(seat_games=len(seats), **summary)


def writer(f, row):
    table = csv.DictWriter(f, fieldnames=list(row))
    table.writeheader()
    return table


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build(folder, a, b, roster, output, policy=BASELINE, focus=2, require_positions=False):
    require(not output.exists(), "supply a new output folder")
    h, games = schedule(a, b, policy)
    cards = json.loads(roster.read_text(encoding="utf-8-sig"), object_pairs_hook=pairs.unique_fields)
    facts = {card["name"]: card for card in cards.values()}
    require(len(facts) == len(cards), "ambiguous roster")
    members = ({deck["commander"] for deck in h["manifest"]}
               | {m["card"] for d in h["manifest"] for m in d["main"]})
    require(set(cards) == members, "roster and deck membership differ")
    labels = deck_aliases(h["decks"])
    groups = defaultdict(list)
    position_rows = 0
    examples = []
    manifest = {}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as raw:
        temp = Path(raw) / "audit"
        temp.mkdir()
        with ((temp / "decisions.csv").open("w", encoding="utf8", newline="") as d,
              (temp / "seats.csv").open("w", encoding="utf8", newline="") as f):
            commands = seats_csv = None
            for key, game in games.items():
                path = folder / f"{key}.jsonl"
                result = read_trial(path, lambda _, r: project(r, facts))
                match(result, game, h)
                winner = game["outcome"]["winner"]
                policy_loss = game["policies"][winner] != policy
                if require_positions:
                    require(all(r["position"] for r in result.rows), f"missing position in {key}")
                manifest[key] = dict(sha256=result.digest, decisions=len(result.rows),
                                     winner=winner, seed=game["seed"], first=game["first"],
                                     game_ms=game["game_ms"], candidate_loss=policy_loss)
                seats = defaultdict(list)
                for row in result.rows:
                    position_rows += row["position"]
                    actor = row["actor"]
                    slot = game["input_slots"][actor]
                    seats[actor].append(row)
                    candidate = game["policies"][actor] == policy
                    lost = actor != winner
                    full = dict(game=key, seat_alias=cell(labels[game["decks"][actor]]),
                                input_slot=slot, policy=cell(game["policies"][actor]),
                                candidate_loss=policy_loss, lost=lost, **row)
                    if commands is None:
                        commands = writer(d, full)
                    commands.writerow(full)
                    if candidate and lost and row["score"] in (0, 1, 2):
                        examples.append(full)
                require(len(seats) == 4, "missing seat")
                for actor, rows in seats.items():
                    slot = game["input_slots"][actor]
                    candidate = game["policies"][actor] == policy
                    lost = actor != winner
                    groups["candidate" if candidate else "reference"].append(rows)
                    if candidate and policy_loss:
                        groups["candidate_in_losses"].append(rows)
                    if candidate and lost:
                        groups["candidate_losing_seats"].append(rows)
                    if slot == focus:
                        groups["focus_all"].append(rows)
                        if lost:
                            groups["focus_candidate_losses" if candidate else "focus_reference_losses"].append(rows)
                    stats = summarize(rows)
                    seat = dict(game=key, seed=game["seed"], first=game["first"], actor=actor,
                                input_slot=slot, seat_alias=cell(labels[game["decks"][actor]]),
                                policy=cell(game["policies"][actor]), lost=lost, candidate_loss=policy_loss,
                                **{k: json.dumps(v, sort_keys=True) if isinstance(v, dict) else v
                                   for k, v in stats.items()})
                    if seats_csv is None:
                        seats_csv = writer(f, seat)
                    seats_csv.writerow(seat)
        times = sorted(row["game_ms"] for row in games.values())
        summary = dict(
            benchmark_ms=dict(median=median(times), p95=times[math.ceil(.95 * len(times)) - 1],
                              maximum=max(times), at_least_one_second=sum(ms >= 1000 for ms in times)),
            method="visible-objectives-v2", position_rows=position_rows,
            candidate=policy, focus=focus, games=len(manifest),
            losses=sum(m["candidate_loss"] for m in manifest.values()), trace_digest=manifest,
            inputs={label: digest(p) for label, p in (("a", a), ("b", b), ("printed", roster))},
            groups={name: group_stats(seats) for name, seats in groups.items()},
            review_cases=len(examples), human_grades=0,
        )
        with (temp / "review.csv").open("w", encoding="utf8", newline="") as f:
            if examples:
                examples.sort(key=lambda r: (r["score"], r["game"], r["index"]))
                writer(f, examples[0]).writerows(examples)
        (temp / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf8")
        temp.rename(output)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("folder", "a", "b", "roster", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--policy", default=BASELINE)
    parser.add_argument("--require-positions", action="store_true")
    parser.add_argument("--focus", type=int, default=2, choices=range(4))
    args = parser.parse_args()
    try:
        report = build(**vars(args))
    except (KeyError, TypeError, ValueError, IndexError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps({k: report[k] for k in ("games", "losses", "review_cases", "human_grades")}))


if __name__ == "__main__":
    main()
