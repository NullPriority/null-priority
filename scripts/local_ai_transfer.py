"""Score fresh parameterized tactical opportunities in five visible decision families."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
from itertools import combinations, product
import json
from pathlib import Path
import random

from quorune.choice_forms import build_action_form
from scripts.local_ai_rubric import Frame, cast, pilot_for_level, sample
from scripts.local_ai_eval import offline, distribution, source_fingerprints
from scripts.tooling_io import sha256_file, write_json


def encode(value):
    return json.dumps(value, separators=(',', ':'), sort_keys=True).encode()


def price(amount):
    return (str(amount - 1) if amount > 1 else '') + 'R'


def sequence(rng, f, label):
    """All sources make red, so auto-payment cannot strand a required color."""
    mana = rng.randint(3, 6)
    menu = [(1, 2), (1, 3), (2, 3), (2, 4), (3, 3), (3, 4), (4, 4), (4, 5), (5, 5), (5, 6), (6, 6)]
    spells = rng.sample([x for x in menu if x[0] <= mana], rng.randint(3, 5))
    # No single spell wins. Include each cast whose remaining budget admits a winning continuation.
    threshold = max(damage for _, damage in spells) + rng.randint(1, 4)
    affordable_wins = [subset for count in range(2, len(spells) + 1)
                       for subset in combinations(range(len(spells)), count)
                       if sum(spells[i][0] for i in subset) <= mana and sum(spells[i][1] for i in subset) >= threshold]
    winning = {i for subset in affordable_wins for i in subset}
    if not winning or len(winning) == len(spells):
        return 'no meaningful sequencing fork'
    f.players[f.rival]['life'] = threshold
    f.mana('R' * mana)
    ids = [f.spell(price(cost), {'damage': damage}, [f.rival]) for cost, damage in spells]
    return f.question(label, 'sequence', 'Retain an affordable multi-spell win this main phase.',
                      [cast(aid, f.rival) for i, aid in enumerate(ids) if i in winning], held=True)


def colors(rng, f, label):
    """A single on-curve spell and a higher-cost card. All land options enter untapped."""
    pool = 'WUBRG'
    available = rng.choices(pool, k=rng.randint(1, 5))
    needle = rng.choice(pool)
    locked = [c for c in available if c == needle] + [needle]
    flex = [c for c in available if c != needle]
    pips = locked + rng.sample(flex, rng.randint(0, len(flex)))
    generic = len(available) + 1 - len(pips)
    cost = (str(generic) if generic else '') + ''.join(sorted(pips))
    others = pool.replace(needle, '')
    lands = [needle] + rng.sample(others, rng.randint(1, 3))
    if rng.random() < .25:
        lands.append(needle)
    rng.shuffle(lands)
    f.mana(available)
    actions = [(f.land(c), c) for c in lands]
    f.card(f.me, 'hand', 'Creature', cost=cost, stats=(len(available) + 1, len(available) + 1))
    f.card(f.me, 'hand', 'Creature', cost=str(len(available)) + rng.choice(others) * 2, stats=(6, 6))
    viable = [aid for aid, color in actions if not (Counter(pips) - Counter([*available, color]))]
    assert len(pips) + generic == len(available) + 1 and 0 < len(viable) < len(actions)
    return f.question(label, 'colors', 'Unlock the only spell castable after one land play.',
                      [(aid, {}) for aid in viable], held=True)


def split(rng, f, label):
    """Allocate ordinary or double-strike damage against three empty boards."""
    rivals = f.seats[1:]
    damage = {}
    for _ in range(rng.randint(3, 5)):
        p = rng.randint(1, 6)
        double = rng.random() < .2
        ref = f.body(f.me, p, rng.randint(1, 6), *(['Double strike'] if double else []))
        damage[ref] = p * (2 if double else 1)
    # Generate life totals from a witness, then grade every allocation independently.
    witness = list(rivals) + rng.choices(rivals, k=len(damage) - 3)
    rng.shuffle(witness)
    for seat in rivals:
        packet = sum(v for target, v in zip(witness, damage.values()) if target == seat)
        f.players[seat]['life'] = max(1, packet - rng.randint(0, 2))
    f.assign('attack', list(damage), rivals)

    def wins(plan):
        totals = Counter()
        for ref, seat in plan.items():
            totals[seat] += damage[ref]
        return all(totals[seat] >= f.players[seat]['life'] for seat in rivals)

    good = [row for row in f.legal if wins(row[1]['attackers'])]
    assert good and len(f.legal) == 4 ** len(damage)
    return f.question(label, 'split', 'Eliminate all three opponents this combat.', good, held=True)


def blocks(rng, f, label):
    """Flying/reach legality and ordinary or trample damage. No other combat abilities."""
    seat = rng.choice(f.seats[1:])
    f.turn.update(active=seat, phase='combat', step='declare_blockers', priority=None)
    f.kind = 'combat.blockers'
    attackers = {}
    for _ in range(rng.randint(2, 4)):
        p = rng.randint(1, 7)
        keywords = [k for k in ('Flying', 'Trample') if rng.random() < .36]
        ref = f.body(seat, p, rng.randint(1, 7), *keywords, tap=1, atk=f.me)
        f.combat['atk'][ref] = f.me
        attackers[ref] = p, keywords
    domains, toughness = {}, {}
    for _ in range(rng.randint(2, 4)):
        q = rng.randint(1, 6)
        k = rng.choice([None, None, 'Reach', 'Flying'])
        ref = f.body(f.me, rng.randint(1, 6), q, *([k] if k else []))
        valid = [a for a, (_, keys) in attackers.items() if 'Flying' not in keys or k]
        if valid:
            domains[ref] = f.ordered(valid)
            toughness[ref] = q
    if len(domains) < 2:
        return 'fewer than two eligible blockers'
    f.ctx = {'blockers': f.ordered(domains), 'legal_blocks': domains, 'minimum_blockers': {},
             'declaration_constraints': {'domains': domains, 'requirements': [], 'restrictions': [], 'maximum_requirements': 0}}
    f.offer({'action': 'block', 'id': 'block'}, (
        {'blocks': {r: target for r, target in zip(domains, choices) if target}}
        for choices in product(*([None, *refs] for refs in domains.values()))))

    def damage(plan):
        absorbed = Counter()
        for blocker, attacker in plan.items():
            absorbed[attacker] += toughness[blocker]
        return sum(max(0, p - absorbed[ref]) for ref, (p, keys) in attackers.items()
                   if 'Trample' in keys or not absorbed[ref])

    costs = [damage(reply['blocks']) for _, reply in f.legal]
    best, worst = min(costs), max(costs)
    if best == worst:
        return 'no damage difference'
    life = rng.randint(best + 1, min(worst, best + 3))
    f.players[f.me]['life'] = life
    return f.question(label, 'blocks', 'Survive the unmodified combat step by any legal blocks.',
                      [row for row, loss in zip(f.legal, costs) if loss < life], held=True)


def rescue(rng, f, label):
    """A four-player one-spell survival window. The attacker and two uninvolved rivals are distinct."""
    seat, other, last = rng.sample(list(f.seats[1:]), 3)
    f.turn.update(active=seat, phase='combat', step='declare_blockers')
    cost, burn = rng.choice([(1, 2), (1, 3), (2, 3), (3, 4), (4, 5)])
    f.mana('R' * cost)
    f.players[seat]['life'] = rng.randint(1, burn) if rng.random() < .35 else rng.randint(burn + 1, 30)
    f.players[other]['life'] = rng.randint(1, burn)
    f.players[last]['life'] = rng.randint(5, 35)
    attackers = {}
    for _ in range(rng.randint(1, 4)):
        p, q = rng.randint(1, 7), rng.randint(1, 7)
        marked = rng.randrange(q)
        keys = ['Indestructible'] if rng.random() < .15 else []
        ref = f.body(seat, p, q, *keys, tap=1, atk=f.me, dmg=marked)
        f.combat['atk'][ref] = f.me
        attackers[ref] = p, bool(not keys and q - marked <= burn)
    total = sum(p for p, _ in attackers.values())
    life = f.players[f.me]['life'] = rng.randint(1, total)
    good = [r for r, (p, killable) in attackers.items() if killable and total - p < life]
    if f.players[seat]['life'] <= burn:
        good.append(seat)
    if not good:
        return 'no rescue possible'
    decoy = f.body(other, rng.randint(3, 9), rng.randint(1, 7))
    targets = [*f.seats, *attackers, decoy]
    rng.shuffle(targets)
    spell = f.spell(price(cost), {'damage': burn}, targets)
    return f.question(label, 'rescue', 'Survive through damage by eliminating the attacking player or enough attacking power.',
                      [cast(spell, target) for target in good], held=True)


BUILDERS = [sequence, colors, split, blocks, rescue]


def prepare(seed_value, per_family):
    master = random.Random(seed_value)
    inputs = set()
    rejected = Counter()
    cases = []
    for build in BUILDERS:
        count = 0
        while count < per_family:
            if sum(rejected.values()) > len(BUILDERS) * per_family * 100:
                raise RuntimeError("Unable to generate distinct nontrivial scenarios")
            seed = master.getrandbits(64)
            rng = random.Random(seed)
            seats = 2 if build is sequence or (build in (blocks, colors) and count % 2 == 0) else 4
            shift, reverse = rng.randrange(seats), rng.choice([False, True])
            q = build(rng, Frame(shift, reverse, seats), f'case-{len(cases) + 1:03}')
            if isinstance(q, str):
                rejected[q] += 1
                continue
            digest = hashlib.sha256(encode((q.observation, q.decision))).hexdigest()
            if digest in inputs:
                rejected['duplicate frame'] += 1
                continue
            inputs.add(digest)
            assert q.held_out and 0 < len(q.preferred) < len(q.legal)
            assert q.observation['principal'] == 'pilot:' + q.decision['actor']
            for owner, row in q.observation['state']['players'].items():
                assert ('hand' in row) == (owner == q.decision['actor'])
                assert 'library' not in row
            for item in q.decision['legal_actions']:
                raw = dict(item)
                form = raw.pop('form', None)
                assert form == build_action_form(raw, decision_kind=q.decision['kind'], context=q.decision['ctx'])
                if form:
                    assert form['v'] == 1
            meta = dict(name=q.name, family=q.band, seats=seats, seed=seed, actor=q.decision['actor'],
                        shift=shift, reverse=reverse, frame_sha256=digest, canonical_replies=len(q.legal),
                        preferred_replies=len(q.preferred), key_sha256=hashlib.sha256(encode(q.preferred)).hexdigest())
            cases.append((q, meta))
            count += 1
    return cases, dict(rejected)


def evaluate(seed, per_family):
    cases, exclusions = prepare(seed, per_family)
    manifest = [meta for _, meta in cases]
    fingerprint = hashlib.sha256(encode(manifest)).hexdigest()

    levels = {}
    attempts = []
    with offline(attempts):
        for level in range(1, 6):
            rows = []
            for question, meta in cases:
                pilot = pilot_for_level(difficulty=level)
                row = sample(question, pilot, meta["shift"], meta["reverse"])
                row["fallback"] = pilot.last_metrics.get("fallback", False)
                row["exhausted"] = pilot.last_metrics.get("budget_exhausted", False)
                rows.append(row)
            levels[level] = {
                "total": dict(Counter(r["grade"] for r in rows)),
                "by_family": {f.__name__: dict(Counter(r["grade"] for r in rows if r["band"] == f.__name__))
                              for f in BUILDERS},
                "latency_ms": distribution([r["decision_ms"] for r in rows]),
                "fallback": sum(r["fallback"] for r in rows),
                "exhausted": sum(r["exhausted"] for r in rows),
                "rows": rows,
            }
    uniform = {f.__name__: sum(len(q.preferred) / len(q.legal) for q, _ in cases if q.band == f.__name__) / per_family
               for f in BUILDERS}
    return {
        "scope": "Generated seat projections and v1 forms. Success is a tactical objective, not a game win.",
        "seed": seed, "per_family": per_family, "cases": manifest, "matrix_sha256": fingerprint,
        "excluded_before_policy": exclusions, "blocked_external_attempts": len(attempts),
        "uniform_reply_expected_fraction": uniform, "levels": levels,
        "sources": {**source_fingerprints(), "generator": sha256_file(Path(__file__)),
                    "rubric": sha256_file(Path(__file__).with_name("local_ai_rubric.py"))},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=2026122983)
    parser.add_argument("--per-family", type=int, default=60)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.per_family <= 200:
        parser.error("Choose between 1 and 200 cases per family per run.")
    result = evaluate(args.seed, args.per_family)
    write_json(args.output, result, atomic=True)
    for level, row in result["levels"].items():
        print(level, row["total"], row["latency_ms"])
    return int(bool(result["blocked_external_attempts"]) or any(
        row["total"].get("invalid") or row["total"].get("error") for row in result["levels"].values()
    ))


if __name__ == "__main__":
    raise SystemExit(main())
