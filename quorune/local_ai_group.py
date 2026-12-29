"""Compare a visible team effect to attacking with the current board."""
from __future__ import annotations

from .local_ai_features import description
from .local_ai_exchange import Unit, intercept
from .local_ai_observation import number
from .local_ai_outlook import _cast_without, _hits, _ready


def _eligible(unit, info):
    return (number(unit.get("p")) >= info.get("minimum_power", 0)
            and set(info.get("team_colors", ())).issubset(unit.get("colors", ())))


def _change(group, info):
    maximum = max((number(c.get("p")) for c in group), default=0)
    boost = maximum if info.get("team_maximum_power") else number(info.get("team_power"))
    toughness = boost if info.get("team_maximum_power") else number(info.get("team_toughness"))
    return [{**unit, "p": number(unit.get("p")) + boost, "q": number(unit.get("q")) + toughness,
             "k": (*unit.get("k", ()), *info.get("team", ()))} if _eligible(unit, info) else unit for unit in group]


def _protection(board, info, group, guards, color):
    covered = []
    for unit in group:
        if not _eligible(unit, info):
            continue
        available = [g for g in guards if intercept(Unit.read(g), Unit.read(unit))]
        if available and all(color in g.get("colors", ()) for g in available):
            covered.append(unit["id"])
    return covered


def _attack_gain(board, group, info, colors=()):
    best = (0., None, False)
    attacks = board.combat.get("atk", {})
    assigned = board.combat.get("blk", {}) if board.turn.get("step") == "declare_blockers" else None
    improved = _change(group, info)
    for seat, player in board.players.items():
        if seat == board.seat:
            continue
        guards = [c for c in board.boards[seat] if "p" in c and not c.get("tap")]
        if len(guards) > 14:
            continue
        if attacks:
            units = [c for c in group if attacks.get(c["id"]) == seat]
            after = [c for c in improved if attacks.get(c["id"]) == seat]
        else:
            units = [c for c in group if _ready(c)]
            after = [c for c in improved if _ready(c)]
        if not after or len(after) > 14:
            continue
        already, damage = _hits(board, seat, units, guards, assigned=assigned)
        if already:
            continue
        for color in colors or (None,):
            free = _protection(board, info, after, guards, color) if color and not assigned else ()
            fatal, projected = _hits(board, seat, after, guards, free=free, assigned=assigned)
            delta = min(projected, player["life"]) - damage
            score = (301 if fatal else 0) + max(0, delta)
            if score > best[0]:
                best = score, color, fatal
    return best


def group_effect(board, candidate, card, info):
    if ("team" not in info or board.stack or board.turn.get("active") != board.seat
            or board.turn.get("step") not in ("main", "beginning_combat", "declare_attackers", "declare_blockers")
            or board.turn.get("phase") == "postcombat_main"):
        return None
    colors = ("W", "U", "B", "R", "G") if info.get("team_protection") else ()
    if not colors and not (info.get("team_maximum_power") or number(info.get("team_power")) > 0 or
                           "trample" in info["team"] or "double strike" in info["team"]):
        return None
    group = _cast_without(board, candidate)
    if not group or len(group) > 14:
        return None
    score, _, lethal = _attack_gain(board, group, info, colors)
    if lethal:
        return min(330., score), "Change the attack so the defenders cannot absorb lethal damage"
    if not score:
        return -2., "Keep a team effect that cannot improve this attack"
    if (board.turn.get("phase") == "precombat_main" and
            (candidate.kind == "activate" or "Instant" in card.get("t", ""))):
        return -2., "Finish developing attackers before committing the team effect"
    if score >= 4 or "Sorcery" in card.get("t", ""):
        return 12. + score, "Increase the damage that can get through the opposing blockers"
    return None


def group_color(board, candidate, history):
    """Use only offered colors and remember the choice pending a visible grant."""
    ref = board.context.get("stack")
    if not isinstance(ref, str):
        return
    info = description(board.cards.get(ref, {}))
    if not info.get("team_protection") or "choice" not in candidate.choices:
        return
    field = next((f for f in (candidate.action.get("form") or {}).get("fields", ())
                  if f.get("name") == "choice" and f.get("control") == "select"), None)
    if not field:
        return
    colors = [o["value"] for o in field.get("options", ()) if o.get("available", True)
              and o.get("value") in ("W", "U", "B", "R", "G")]
    if not colors:
        return
    spells = [board.cards.get(item["id"], {}) for item in board.stack if item.get("ctl") != board.seat
              and any(board.controller.get(r) == board.seat for r in item.get("targets", ()))]
    color = next((c for spell in spells for c in spell.get("colors", ()) if c in colors), None)
    group = [c for c in board.boards[board.seat] if "p" in c]
    if not color:
        _, color, _ = _attack_gain(board, group, info, colors)
    if color is not None:
        candidate.choices["choice"] = color
        history.protected = {c["id"]: color for c in group if _eligible(c, info)}
