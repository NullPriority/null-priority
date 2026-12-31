"""Compact public board encoder for the local challenger and offline fitting."""
from __future__ import annotations

import math
from .local_ai_observation import keywords, number, power


FEATURES = (
    "life", "poison_margin", "commander_margin", "hand", "land", "bodies",
    "power", "toughness", "evasive", "durable", "engines", "mana_value",
    "blockers", "lifelink", "commander_power", "clock", "incoming", "active",
)


def vector(player, permanents, *, rivals, active=False):
    """One row per live seat. Only public quantities enter the learned model."""
    life = player.get("life", 40)
    prior = max((r.get("amount", 0) for r in player.get("cmd_dmg", ())), default=0)
    land = bodies = force = health = reach = durable = engines = material = ready = gain = commander = 0
    for card in permanents:
        if "Land" in card.get("t", ""):
            land += 1
        else:
            material += min(8, max(0, number(card.get("mv"))))
        if any(row.get("_engine") for row in card.get("effects", {}).values()):
            engines += 1
        if "p" not in card:
            continue
        keys = keywords(card)
        attack = 0 if "defender" in keys else power(card)
        bodies += 1
        ready += int(not card.get("tap"))
        force += attack
        health += max(0, number(card.get("q")) - number(card.get("dmg")))
        reach += attack * bool(keys & {"flying", "menace", "trample", "unblockable"})
        durable += bool(keys & {"hexproof", "indestructible", "ward", "protection", "shroud"})
        gain += attack * ("lifelink" in keys)
        commander = max(commander, attack if card.get("cmd") else 0)
    fastest = min((max(1, lp) for lp, _ in rivals), default=40)
    danger = max((p for _, p in rivals), default=0)
    return (
        min(60, max(0, life)) / 20, -min(10, player.get("poison", 0)) / 5, -min(21, prior) / 10,
        min(12, player.get("hand_n", 0)) / 5, min(10, land) / 6,
        math.log1p(bodies), math.log1p(force) / 2, math.log1p(health) / 2,
        math.log1p(reach) / 2, min(5, durable), min(6, engines),
        math.log1p(material) / 2, math.log1p(ready), math.log1p(gain),
        math.log1p(commander), min(2, force / fastest), -min(2, danger / max(1, life)), float(active),
    )


def table_features(board):
    """A seat-equivariant table, with no identities or opponent private card rows."""
    return {s: vector(player, board.boards[s], active=board.turn.get("active") == s,
                      rivals=[(other["life"], board.future_damage[t])
                              for t, other in board.players.items() if t != s])
            for s, player in board.players.items()}


def predict(rows, weights):
    logits = {s: sum(x * w for x, w in zip(row, weights, strict=True)) for s, row in rows.items()}
    high = max(logits.values())
    exps = {s: math.exp(x - high) for s, x in logits.items()}
    total = sum(exps.values())
    return {s: n / total for s, n in exps.items()}
