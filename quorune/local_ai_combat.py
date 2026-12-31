"""Construct declarations from projected domains and reuse engine constraint predicates."""
from __future__ import annotations

from collections import defaultdict, deque
from itertools import combinations, islice, product

from .combat_constraints import DeclarationRequirement, DeclarationRestriction
from .local_ai_observation import keywords, number, power, value


def _kills(attacker, defender):
    return ("indestructible" not in keywords(defender) and power(attacker) > 0
            and ("deathtouch" in keywords(attacker)
                 or power(attacker) >= number(defender.get("q"), 1) - number(defender.get("dmg"))))


def _can_intercept(card, attacker):
    if card.get("tap") or "p" not in card:
        return False
    return "flying" not in keywords(attacker) or bool(keywords(card) & {"flying", "reach"})


def _lethal_threshold(player, card):
    threshold = player.get("life", 40)
    if "infect" in keywords(card):
        threshold = 10 - player.get("poison", 0)
    if card.get("cmd"):
        prior = sum(row["amount"] for row in player.get("cmd_dmg", ())
                    if row["cid"] in (card.get("cmd_id"), card.get("cid")))
        threshold = min(threshold, 21 - prior)
    return threshold


def _finishing_attack(board, domains, attackers, defenses):
    """Estimate one combat from public information, assuming one block per creature.

    First account for evasion, then let defenders absorb the largest ordinary
    attackers. Stop when the remaining damage is sufficient to conserve blockers
    against other players. The declaration still has to satisfy all constraints.
    """
    unstoppable = set(board.context.get("unblockable_attackers", ()))
    rivals = sorted(defenses, key=board.pressure, reverse=True)
    for seat in rivals:
        player = board.players[seat]
        blockers, flyers = defenses[seat]
        direct, contested = [], []
        for ref in attackers:
            if seat not in domains[ref]:
                continue
            card = board.cards.get(ref, {})
            damage = power(card)
            if not damage:
                continue
            abilities = keywords(card)
            interceptors = flyers if "flying" in abilities else blockers
            if ref in unstoppable or len(interceptors) < (2 if "menace" in abilities else 1):
                if damage >= _lethal_threshold(player, card):
                    return {ref: seat}
                direct.append(ref)
            else:
                contested.append(ref)
        blockable = set(contested)
        for infect in (False, True):
            needed = 10 - player.get("poison", 0) if infect else player["life"]
            available = len(blockers)
            swing = {}
            for ref in (*direct, *contested):
                card = board.cards[ref]
                if ("infect" in keywords(card)) != infect:
                    continue
                swing[ref] = seat
                if available and ref in blockable:
                    available -= 1
                    continue
                needed -= power(card)
                if needed <= 0:
                    return swing
    return {}


def _reserve_defenders(board, attack):
    """Keep the least expensive viable blocks needed against a public counterattack."""
    if not attack:
        return {}
    result = dict(attack)
    home = [card for card in board.boards[board.seat] if "p" in card and not card.get("tap")]
    for seat, enemies in board.boards.items():
        if seat == board.seat or board.future_damage[seat] < board.me["life"]:
            continue
        enemies = sorted((c for c in enemies if "defender" not in keywords(c) and power(c)),
                         key=power, reverse=True)
        free = [c for c in home if c["id"] not in result or "vigilance" in keywords(c)]
        held = [c for c in home if c["id"] in result and "vigilance" not in keywords(c)]
        held.sort(key=lambda c: (power(c), value(c)))
        remaining = sum(map(power, enemies))
        for attacker in enemies:
            if remaining < board.me["life"]:
                break
            count = 2 if "menace" in keywords(attacker) else 1
            candidates = [c for c in (*free, *held) if _can_intercept(c, attacker)]
            if len(candidates) < count:
                continue
            block = candidates[:count]
            prevented = power(attacker)
            if "trample" in keywords(attacker):
                prevented = min(prevented, sum(max(0, number(c.get("q")) - c.get("dmg", 0)) for c in block))
            remaining -= prevented
            for defender in block:
                if defender in free:
                    free.remove(defender)
                else:
                    held.remove(defender)
                    result.pop(defender["id"])
    return result


def _attack(board, domains):
    chosen = {}
    attackers = sorted(domains, key=lambda r: -power(board.cards.get(r, {})))
    defenses = {}
    for seat in board.players:
        if seat != board.seat:
            blockers = [c for c in board.boards[seat] if _can_intercept(c, {})]
            defenses[seat] = blockers, [c for c in blockers if keywords(c) & {"flying", "reach"}]
    if board.enhanced:
        lethal = _finishing_attack(board, domains, attackers, defenses)
        if lethal:
            return lethal
    risks = {}
    for ref in attackers:
        card = board.cards.get(ref, {})
        damage = power(card)
        best = 0
        for target in domains[ref]:
            ground, flying = defenses.get(target, ((), ()))
            blockers = flying if "flying" in keywords(card) else ground
            if ref in board.context.get("unblockable_attackers", ()):
                blockers = []
            if "menace" in keywords(card) and len(blockers) < 2:
                blockers = []
            player = board.players.get(target, {})
            needed = _lethal_threshold(player, card)
            score = damage + board.pressure(target) + (2 if target in chosen.values() else 0)
            if not blockers and damage >= needed:
                score += 100
            if target not in board.players:
                score = value(board.cards.get(target, {})) * .45
            if board.enhanced and blockers:
                key = target, damage, card.get("q"), card.get("dmg"), frozenset(keywords(card)), value(card)
                if key not in risks:
                    risks[key] = max((value(card) - (value(c) if _kills(card, c) else 0)
                                      for c in blockers if _kills(c, card)), default=0)
                if risks[key] > 1 and "trample" not in keywords(card):
                    score -= 2 * risks[key] + 4
            if not damage:
                score -= 30
            if score > best:
                best = score
                chosen[ref] = target
    return _reserve_defenders(board, chosen) if board.difficulty == 4 else chosen


def _block_profile(card):
    # Exactly the inputs used by _kills and gain. Identity is never a score.
    return power(card), number(card.get("q"), 1), number(card.get("dmg")), frozenset(keywords(card)), value(card)


def _block(board, domains, budget):
    # Preserve the full issued domain and tie order. An interchangeable token
    # pool needs one trade calculation per opposing profile, not one per pair.
    pools = {}
    eligible = defaultdict(list)
    for index, (ref, options) in enumerate(domains.items()):
        card = board.cards.get(ref, {})
        profile = _block_profile(card)
        key = profile, tuple(options)
        if key not in pools:
            pools[key] = deque()
            for attacker in options:
                eligible[attacker].append((profile, card, pools[key]))
        pools[key].append((index, ref))

    threats = set(eligible)
    threats.update(a for a, target in board.combat.get("atk", {}).items() if target == board.seat)

    def urgency(ref):
        attacker = board.cards.get(ref, {})
        damage = power(attacker)
        scarce = -sum(len(pool) for _, _, pool in eligible[ref]) if board.enhanced else 0
        return damage >= _lethal_threshold(board.me, attacker), scarce, damage, ref

    incoming = sorted(threats, key=urgency, reverse=True)
    remaining = sum(power(board.cards.get(a, {})) for a in incoming)
    chosen, gains = {}, {}
    for ref in incoming:
        if not budget.expand():
            break
        card = board.cards.get(ref, {})
        attacker = _block_profile(card)
        danger = remaining >= board.me["life"] or urgency(ref)[0]
        count = max(1, board.context.get("minimum_blockers", {}).get(ref, 1))
        ranked = []
        for profile, blocker, pool in eligible[ref]:
            if not pool:
                continue
            pair = attacker, profile
            if pair not in gains:
                if not budget.expand():
                    return chosen
                gains[pair] = ((value(card) if _kills(blocker, card) else 0)
                               - (value(blocker) if _kills(card, blocker) else 0) + power(card) * .55)
            for index, piece in islice(pool, count):
                ranked.append((-gains[pair], index, piece, pool))
        if len(ranked) < count:
            continue
        group = sorted(ranked)[:count]
        if not danger and sum(row[0] for row in group) > 0:
            continue
        for _, _, piece, pool in group:
            pool.popleft()
            chosen[piece] = ref
        remaining -= power(card)
    return chosen


def _damage_estimate(board, refs, blockers, *, attacking):
    """Estimate this public combat only. Each guard spends one block."""
    left = list(blockers)
    total = 0
    for ref in refs:
        card = board.cards[ref]
        damage = power(card)
        abilities = keywords(card)
        if "infect" in abilities:
            continue
        eligible = [b for b in left if _can_intercept(b, card)]
        if attacking and ref in board.context.get("unblockable_attackers", ()):
            eligible = []
        count = 2 if "menace" in abilities else 1
        if len(eligible) >= count:
            eligible.sort(key=lambda b: number(b.get("q")), reverse=True)
            if "trample" in abilities:
                for i, guard in enumerate(eligible):
                    damage = max(0, damage - max(0, number(guard.get("q")) - guard.get("dmg", 0)))
                    left.remove(guard)
                    if i + 1 >= count and not damage:
                        break
            else:
                damage = 0
                for guard in eligible[:count]:
                    left.remove(guard)
        total += damage
    return total


def _attack_lines(board, domains, preferred, valid, budget):
    """Try simultaneous finishes. Cache forecasts within this declaration only."""
    if not domains or len(domains) > 6:
        return preferred
    attackers = sorted(domains, key=lambda r: -power(board.cards.get(r, {})))
    rivals = [s for s in board.players if s != board.seat]
    minimum = min((board.players[s]["life"] for s in rivals), default=999)
    if sum(power(board.cards.get(r, {})) for r in attackers) < minimum:
        return preferred
    # Avoid exponential work on big token boards, even with a small attacking side.
    if any(len(cards) > 32 for cards in board.boards.values()):
        return preferred
    counterattacks = {s: sorted((c["id"] for c in board.boards[s] if power(c) and "defender" not in keywords(c)),
                               key=lambda r: -power(board.cards[r])) for s in rivals}
    hits, retaliation = {}, {}
    best, answer = None, preferred
    menus = [[*(s for s in domains[ref] if s in rivals), None] for ref in attackers]
    for i, values in enumerate(product(*menus)):
        if i >= 768 or not budget.expand():
            break
        assignment = {r: s for r, s in zip(attackers, values, strict=True) if s is not None}
        if not assignment or not valid(assignment):
            continue
        dead = []
        for s in rivals:
            refs = tuple(r for r in assignment if assignment[r] == s)
            if not refs:
                continue
            if (s, refs) not in hits:
                hits[s, refs] = _damage_estimate(board, refs, board.boards[s], attacking=True)
            if hits[s, refs] >= board.players[s]["life"]:
                dead.append(s)
        if not dead:
            continue
        if len(dead) == len(rivals):
            return assignment
        reserved = [c for c in board.boards[board.seat] if not c.get("tap") and "p" in c
                    and (c["id"] not in assignment or "vigilance" in keywords(c))]
        exposed = 0
        for s in rivals:
            if s in dead:
                continue
            key = s, tuple(c["id"] for c in reserved)
            if key not in retaliation:
                retaliation[key] = _damage_estimate(board, counterattacks[s], reserved, attacking=False)
            exposed = max(exposed, retaliation[key])
        if exposed >= board.me["life"]:
            continue
        utility = (len(dead), sum(board.threat[s] for s in dead), -exposed, -len(assignment),
                   -sum(value(board.cards[r]) for r in assignment))
        if best is None or utility > best:
            best, answer = utility, assignment
    return answer


def _survival_blocks(board, domains, preferred, valid, budget):
    """Repair lethal damage when a greedy trade would leave the wrong attacker free."""
    if not 1 <= len(domains) <= 5:
        return preferred
    incoming = {a for a, s in board.combat.get("atk", {}).items() if s == board.seat}
    if not incoming or len(incoming) > 8:
        return preferred
    hits = {r: power(board.cards.get(r, {})) for r in incoming}
    lethal = {r: _lethal_threshold(board.me, board.cards.get(r, {})) for r in incoming}
    trample = {r for r in incoming if "trample" in keywords(board.cards.get(r, {}))}
    toughness = {b: max(0, number(board.cards[b].get("q")) - board.cards[b].get("dmg", 0))
                 for b in domains if b in board.cards}
    if len(toughness) != len(domains):
        return preferred

    def loss(plan):
        remaining = hits.copy()
        for b, a in plan.items():
            if a in remaining:
                remaining[a] = max(0, remaining[a] - toughness[b]) if a in trample else 0
        return (sum(remaining.values()) >= board.me["life"]
                or any(n >= lethal[r] for r, n in remaining.items()))

    if not loss(preferred):
        return preferred
    # One block per creature is a conservative subset of multi-block grants.
    # Search dangerous attackers first and preserve the complete greedy answer.
    menus = [sorted(options, key=lambda a: -hits.get(a, 0)) + [None] for options in domains.values()]
    for index, values in enumerate(product(*menus)):
        if index >= 1024 or not budget.expand():
            break
        proposal = {b: a for b, a in zip(domains, values, strict=True) if a is not None}
        if not loss(proposal) and valid(proposal):
            return proposal
    return preferred


def _check(rows, cls, id_field):
    for row in rows:
        args = dict(row)
        args[id_field] = args.pop("id")
        for key in ("variables", "options"):
            if key in args:
                args[key] = tuple(args[key])
        yield cls(**args)


def declaration(board, field, budget):
    constraints = board.context.get("declaration_constraints") or {}
    priced = {(row["variable"], row["option"]) for row in constraints.get("costed_options", ())}
    domains = {}
    for row in field["rows"]:
        key = row["value"]
        if priced:
            domains[key] = [o["value"] for o in row["options"] if (key, o["value"]) not in priced]
        else:
            domains[key] = [o["value"] for o in row["options"]]
    attack = field["name"] == "attackers"
    requirements = list(_check(constraints.get("requirements", ()), DeclarationRequirement, "requirement_id"))
    restrictions = list(_check(constraints.get("restrictions", ()), DeclarationRestriction, "restriction_id"))
    def valid(selection):
        return (sum(r.satisfied_by(selection) for r in requirements) == constraints.get("maximum_requirements", 0)
                and not any(r.error(selection) for r in restrictions)
                and not any(0 < sum(ref in a if isinstance(a, list) else a == ref for a in selection.values()) < count
                            for ref, count in field.get("minimum_group_sizes", {}).items()))

    empty = valid({}) and (not attack or board.context.get("allows_empty_attack", True))
    if budget.retry and empty:
        return {}
    preferred = _attack(board, domains) if attack else _block(board, domains, budget)
    if constraints.get("conditional_attack_groups") and preferred:
        for key, options in domains.items():
            if options:
                preferred.setdefault(key, options[0])
    if valid(preferred) and (preferred or empty):
        if attack and board.difficulty == 4 and not constraints.get("conditional_attack_groups"):
            return _attack_lines(board, domains, preferred, valid, budget)
        if not attack and board.difficulty == 4:
            return _survival_blocks(board, domains, preferred, valid, budget)
        return preferred
    # Lazily repair only constrained declarations. Never enumerate a token board's power set.
    def alternatives(key):
        options = domains[key]
        first = preferred.get(key)
        yield first
        for option in options:
            if option != first:
                yield option
        if first is not None:
            yield None
        capacity = constraints.get("capacities", {}).get(key, 1)
        for n in range(2, min(capacity, len(options)) + 1):
            yield from combinations(options, n)

    keys = sorted(domains, key=lambda k: any(r.variable == k for r in requirements))
    # Depth-first, with lazy per-blocker choices (including multi-block).
    stack = [alternatives(keys[0])] if keys else []
    current = {}
    while stack and budget.expand():
        key = keys[len(stack) - 1]
        current.pop(key, None)
        try:
            option = next(stack[-1])
        except StopIteration:
            stack.pop()
            continue
        if option:
            current[key] = list(option) if isinstance(option, tuple) else option
        if len(stack) < len(keys):
            stack.append(alternatives(keys[len(stack)]))
        elif valid(current):
            return current
    if empty:
        return {}
    raise ValueError("No complete mandatory declaration within the search budget")


def damage(field):
    if "default" in field:
        return field["default"]  # authoritative lethal-before-spill recommendation
    return [{"source": ref, "target": row["targets"][0], "amount": row["power"]}
            for ref, row in field["combat"]["damage_sources"].items()
            if row["power"] and row["targets"]]
