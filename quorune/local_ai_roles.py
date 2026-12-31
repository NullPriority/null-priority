"""Compare temporary answers with passing on the same seat-visible position.

This is an estimate over issued choices. No effect is executed here. Leave
unrecognized and mixed-purpose offers to their ordinary utility evaluation.
"""
from __future__ import annotations

from .local_ai_forecast import visible_ops
from .local_ai_observation import keywords, number, value


TEAM = "modify_all_matching_permanents_until_end_of_turn"
BOOST = "modify_stats_until_end_of_turn"
GRANT = "grant_keyword_until_end_of_turn"
PREVENT = "create_damage_prevention_shield"
_PROTECT = frozenset(("hexproof", "shroud", "indestructible"))
_REPLIES = frozenset((TEAM, BOOST, GRANT, PREVENT))
_DESTROY = {"destroy", "destroy_targets", "destroy_selected_and_reward_source"}
_DISPLACE = {"exile", "exile_permanent", "bounce", "return_to_hand", "gain_control", "shuffle_into_library"}
_MAX_OBJECTS = 24


def record_window(effect, info):
    """Retain only the scope needed for an action comparison, never a rule or executable predicate."""
    op = effect["op"]
    if op == TEAM:
        query = effect.get("predicate") or {}
        if query.get("controller") == "$controller":
            info["team_types"] = tuple(query.get("types_all", ()))
    elif op == GRANT:
        key = str(effect.get("keyword", "")).lower()
        if key in _PROTECT:
            info["guards"] = (*info.get("guards", ()), key)
    elif op == "destroy_all":
        area = effect.get("set") or {}
        query = area.get("query") or {}
        types = query.get("types_all") or query.get("types_any") or ()
        if (area.get("controller_relation") in ("any", "opponents", "source_controller")
                and not area.get("exclude_source") and len(types) == 1
                and not any(v for k, v in query.items() if k not in ("zones", "types_all", "types_any"))):
            info["sweep_type"] = types[0]
            info["sweep_side"] = area["controller_relation"]
    elif op == PREVENT and effect.get("mode") == "all" and effect.get("subject") == "*":
        scope = effect.get("scope") or {}
        if not scope and effect.get("damage_kind") == "combat":
            info["prevent_combat"] = True
        elif (scope.get("target_controller_relation") == "source_controller"
              and scope.get("source_controller_relation") == "any" and "player" in scope.get("target_kinds", ())):
            info["prevent_player"] = True


def _matches(card, types):
    words = card.get("t", "").lower().split()
    return all(key in words or (key == "creature" and "p" in card) for key in types)


def ignores_prevention(board, seat):
    return any(note.get("unpreventable_combat") for card in board.boards.get(seat, ())
               for note in card.get("forecast", {}).values())


def _eligible(card, info):
    return (_matches(card, info.get("team_types", ()))
            and ("minimum_power" not in info or "p" in card and number(card["p"]) >= info["minimum_power"])
            and set(info.get("team_colors", ())).issubset(card.get("colors", ())))


def _sweep_hits(board, row, effects, note, unit):
    if "destroy_all" not in effects:
        return False
    side = note.get("sweep_side")
    friendly = row.get("ctl") == board.seat
    if (side == "opponents" and friendly) or (side == "source_controller" and not friendly):
        return False
    if note.get("sweep_type"):
        return _matches(unit, (note["sweep_type"],))
    # The compact, pre-scope observation represented a creature wipe by its operation alone.
    return bool((not note or note.get("destroy_creatures")) and not note.get("limited_destruction") and "p" in unit)


def _pending(board):
    """Price a short, top-first stack once per observation. A conditional tax is not a counter."""
    if not hasattr(board, "_response_stack"):
        result = []
        stopped = set()
        for row in board.stack[:_MAX_OBJECTS]:
            if row["id"] in stopped:
                continue
            source = board.cards.get(row["id"], {})
            effects = visible_ops(source)
            if effects.keys() & {"counter_stack", "counter_stack_target"}:
                stopped.update(row.get("targets", ()))
            result.append((row, effects, source.get("forecast", {}).get("spell:front", {})))
        board._response_stack = result
    return board._response_stack


def _saved(board, unit, shields, toughness):
    """Compare surviving one public stack, including protection that is already pending."""
    ref = unit["id"]
    current = keywords(unit)
    remaining = number(unit.get("q")) - number(unit.get("dmg"))
    for row, effects, note in _pending(board):
        aimed = ref in row.get("targets", ())
        if row.get("ctl") == board.seat:
            if aimed:
                current.update(note.get("guards", ()))
            if note.get("team") and _eligible(unit, note):
                current.update(note["team"])
            if aimed:
                continue
        targeted = aimed and row.get("ctl") in board.players and not current.intersection({"hexproof", "shroud"})
        avoidable = targeted and shields.intersection({"hexproof", "shroud"})
        if targeted and (effects.keys() & _DISPLACE or number(effects.get(BOOST)) < 0):
            return bool(avoidable)
        destroyed = (targeted and bool(_DESTROY.intersection(effects))) or _sweep_hits(board, row, effects, note, unit)
        if destroyed and "indestructible" not in current:
            return bool(avoidable or "indestructible" in shields)
        if "p" not in unit or "indestructible" in current:
            continue
        hit = number(effects.get("damage")) if targeted else 0
        if effects.get("_creature_sweep") and not (effects.get("_opponents_only") and row.get("ctl") == board.seat):
            hit += number(effects.get("damage_fixed_set"))
        if targeted and "creature_power_damage" in effects:
            attacker = next((board.cards.get(r, {}) for r in row["targets"]
                             if board.controller.get(r) == row.get("ctl")), {})
            hit += number(attacker.get("p"))
            if hit and "deathtouch" in keywords(attacker):
                return bool(avoidable or "indestructible" in shields)
        if hit > 0:
            remaining -= hit
            if remaining <= 0:
                return bool(avoidable or "indestructible" in shields or remaining + toughness > 0)
    return False


def response_window(board, card, refs, ops, info, *, activated=False):
    """Return a price only for recognized, short-lived, single-purpose responses."""
    if not ops or not ops.keys() <= _REPLIES or not activated and "Instant" not in card.get("t", ""):
        return None
    if PREVENT in ops:
        if not (info.get("prevent_combat") or info.get("prevent_player")):
            return None
        from .local_ai_group import prevent_damage
        return prevent_damage(board, info)
    if TEAM in ops and "team" not in info:
        return None
    team = frozenset(info.get("team", ()))
    grants = frozenset(info.get("guards", ())) | team | {info.get("granted")}
    shields = grants.intersection(_PROTECT)
    boost = number(info.get("team_power", ops.get(BOOST)))
    toughness = number(info.get("team_toughness", info.get("toughness", boost)))
    if not shields and (boost <= 0 or GRANT in ops or team or info.get("team_protection")):
        return None
    if info.get("team_maximum_power") or refs and not all(board.controller.get(r) == board.seat for r in refs):
        return None
    if not refs and TEAM not in ops:
        return None
    group = board.boards[board.seat]
    if len(group) > _MAX_OBJECTS and not refs:
        return None
    affected = ([board.cards[r] for r in refs if r in board.cards] if refs
                else [unit for unit in group if _eligible(unit, info)])
    if board.stack:
        saved = [unit for unit in affected if _saved(board, unit, shields, toughness)]
        if saved:
            return 36. + min(40., sum(value(unit) for unit in saved)), "Save a permanent threatened on the stack"
    combat = board.combat.get("atk", {})
    before_damage = (board.turn.get("step") in ("declare_attackers", "declare_blockers")
                     or board.turn.get("step") == "combat_damage" and board.combat.get("first_strike_step"))
    if not combat or not before_damage:
        return -7., "Keep the response until it changes an outcome"
    if board.turn.get("active") == board.seat and boost > 0:
        if len(refs) == 1 and shields and refs[0] in combat:
            from .local_ai_group import minor_hit
            if minor_hit(board, refs[0], boost):
                return -3., "Keep protection instead of adding incidental damage"
        if TEAM in ops or any(r in combat for r in refs):
            return None  # The attack, commander and poison clocks have their own comparisons.
    if board.turn.get("step") != "declare_attackers" and ("indestructible" in shields or toughness > 0 or boost > 0):
        from .local_ai_group import save_combatants
        gain = save_combatants(board, affected, boost, toughness, "indestructible" in shields)
        if gain > 0:
            return 19. + min(36., gain), "Change the outcome of a declared block"
    return -7., "Keep a trick that cannot change this combat"
