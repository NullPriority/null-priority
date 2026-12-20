"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-117`` (``p2-b3-57``).

Cards covered:
1. Mogg Assassin (``36a6925a-621e-47d6-8cb3-1b2886e1986e``)
   - ``{T}: You choose target creature an opponent controls, and that opponent
     chooses target creature. Flip a coin. If you win the flip, destroy the
     creature you chose. If you lose the flip, destroy the creature your
     opponent chose.``

2. Planar Chaos (``f0864dbb-4d91-4282-a774-7b225e649ca8``)
   - ``At the beginning of your upkeep, flip a coin. If you lose the flip,
     sacrifice this enchantment.``
   - ``Whenever a player casts a spell, that player flips a coin. If they lose
     the flip, counter that spell.``
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MOGG_ASSASSIN_ORACLE_ID = "36a6925a-621e-47d6-8cb3-1b2886e1986e"
MOGG_ASSASSIN_NAME = "Mogg Assassin"
MOGG_ASSASSIN_CAPABILITY = "activated.mogg_assassin.coin_flip_destroy"
MOGG_ASSASSIN_TEMPLATE_ID = "p2-b3-57-mogg-assassin-v1"
MOGG_ASSASSIN_OP = "p2_b3_57_mogg_assassin"
MOGG_ASSASSIN_HANDLER_ID = "choice.p2_b3_57.mogg_assassin.v1"
MOGG_ASSASSIN_EVENT = "p2.b3_57.mogg_assassin.resolved"

PLANAR_CHAOS_ORACLE_ID = "f0864dbb-4d91-4282-a774-7b225e649ca8"
PLANAR_CHAOS_NAME = "Planar Chaos"
PLANAR_CHAOS_UPKEEP_CAPABILITY = "trigger.planar_chaos.upkeep_coin_sacrifice"
PLANAR_CHAOS_UPKEEP_TEMPLATE_ID = "p2-b3-57-planar-chaos-upkeep-v1"
PLANAR_CHAOS_UPKEEP_OP = "p2_b3_57_planar_chaos_upkeep"
PLANAR_CHAOS_UPKEEP_HANDLER_ID = "choice.p2_b3_57.planar_chaos_upkeep.v1"
PLANAR_CHAOS_UPKEEP_EVENT = "p2.b3_57.planar_chaos.upkeep_resolved"

PLANAR_CHAOS_CAST_CAPABILITY = "trigger.planar_chaos.cast_coin_counter"
PLANAR_CHAOS_CAST_TEMPLATE_ID = "p2-b3-57-planar-chaos-cast-v1"
PLANAR_CHAOS_CAST_OP = "p2_b3_57_planar_chaos_cast"
PLANAR_CHAOS_CAST_HANDLER_ID = "choice.p2_b3_57.planar_chaos_cast.v1"
PLANAR_CHAOS_CAST_EVENT = "p2.b3_57.planar_chaos.cast_resolved"

P2_B3_57_ORACLE_IDS: dict[str, str] = {
    MOGG_ASSASSIN_NAME: MOGG_ASSASSIN_ORACLE_ID,
    PLANAR_CHAOS_NAME: PLANAR_CHAOS_ORACLE_ID,
}

P2_B3_57_OPS: frozenset[str] = frozenset(
    {
        MOGG_ASSASSIN_OP,
        PLANAR_CHAOS_UPKEEP_OP,
        PLANAR_CHAOS_CAST_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    return ""


def _is_creature_on_battlefield(host: Any, card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in {t.lower() for t in types}


def _is_indestructible(card: Any) -> bool:
    ann = getattr(card, "annotations", None)
    if not isinstance(ann, Mapping):
        return False
    if ann.get("indestructible") is True:
        return True
    kws = ann.get("keywords")
    if isinstance(kws, (list, tuple, set, frozenset)):
        return any(isinstance(k, str) and k.lower() == "indestructible" for k in kws)
    return False


def _move_to_graveyard(sink: Any, card: Any, *, reason: str) -> None:
    move = getattr(sink, "move_card", None)
    if callable(move):
        move(card.object_id, "graveyard", controller=card.owner)
        return
    old_zone = card.zone
    old_ctrl = card.controller
    for p in sink.state.players.values():
        z = p.zones.get(old_zone)
        if isinstance(z, list) and card.object_id in z:
            z.remove(card.object_id)
    card.zone = "graveyard"
    card.controller = card.owner
    owner_player = sink.state.players.get(card.owner)
    if owner_player is not None:
        owner_player.zones.setdefault("graveyard", []).append(card.object_id)
    sink._log(
        old_ctrl,
        reason,
        f"{card.printed_name} moved to {card.owner}'s graveyard.",
        {"object_id": card.object_id, "ref": card.ref, "from_zone": old_zone, "to_zone": "graveyard"},
    )


def _deterministic_flip_coin(
    sink: Any,
    *,
    flipper: str,
    label: str,
    salt: str = "",
    won_override: bool | None = None,
) -> bool:
    """Flip a coin deterministically (CR 705.1)."""
    if isinstance(won_override, bool):
        won = won_override
    else:
        state = sink.state
        seed = getattr(state, "rng_seed", None)
        if seed is None:
            seed = getattr(state, "seed", None)
        if seed is None:
            cfg = getattr(sink, "config", None) or getattr(state, "config", None)
            seed = getattr(cfg, "seed", 0)
        turn_seq = getattr(state, "turn_sequence", 0)
        anns = getattr(state, "annotations", None)
        flip_index = 0
        if isinstance(anns, list):
            for entry in anns:
                if isinstance(entry, Mapping) and entry.get("kind") == "p2_b3_57_coin_flip":
                    flip_index += 1
        digest = sha256(f"{seed}:{turn_seq}:{flip_index}:{flipper}:{label}:{salt}".encode("utf-8")).digest()
        won = (digest[0] & 1) == 1
    anns = getattr(sink.state, "annotations", None)
    if isinstance(anns, list):
        anns.append(
            {
                "kind": "p2_b3_57_coin_flip",
                "flipper": flipper,
                "label": label,
                "won": won,
            }
        )
    return won


def legal_opponent_creature_refs(host: Any, actor: str) -> tuple[str, ...]:
    """Return sorted refs of all creatures on the battlefield controlled by opponents of ``actor``."""
    refs: list[str] = []
    for card in host.state.cards.values():
        if _is_creature_on_battlefield(host, card) and card.controller != actor:
            refs.append(card.ref)
    return tuple(sorted(set(refs)))


def legal_all_creature_refs(host: Any) -> tuple[str, ...]:
    """Return sorted refs of all creatures currently on the battlefield."""
    refs: list[str] = []
    for card in host.state.cards.values():
        if _is_creature_on_battlefield(host, card):
            refs.append(card.ref)
    return tuple(sorted(set(refs)))


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MoggAssassinIntent:
    actor: str
    source_ref: str
    stack_ref: str
    controller_target_ref: str
    opponent_actor: str
    opponent_target_ref: str
    won_override: bool | None = None


@dataclass(frozen=True, slots=True)
class PlanarChaosUpkeepIntent:
    actor: str
    source_ref: str
    stack_ref: str
    won_override: bool | None = None


@dataclass(frozen=True, slots=True)
class PlanarChaosCastIntent:
    actor: str
    source_ref: str
    stack_ref: str
    caster: str
    spell_stack_ref: str
    won_override: bool | None = None


P2_B3_57_INTENT_TYPES: tuple[type, ...] = (
    MoggAssassinIntent,
    PlanarChaosUpkeepIntent,
    PlanarChaosCastIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_mogg_assassin(sink: Any, intent: MoggAssassinIntent) -> tuple[str, dict[str, Any]]:
    ctrl_target = _card_by_ref(sink, intent.controller_target_ref)
    opp_target = _card_by_ref(sink, intent.opponent_target_ref)

    ctrl_legal = (
        _is_creature_on_battlefield(sink, ctrl_target)
        and ctrl_target is not None
        and ctrl_target.controller != intent.actor
        and (not intent.opponent_actor or ctrl_target.controller == intent.opponent_actor)
    )
    opp_legal = _is_creature_on_battlefield(sink, opp_target)

    if not ctrl_legal and not opp_legal:
        details = {
            "actor": intent.actor,
            "source_ref": intent.source_ref,
            "stack_ref": intent.stack_ref,
            "controller_target_ref": intent.controller_target_ref,
            "opponent_actor": intent.opponent_actor,
            "opponent_target_ref": intent.opponent_target_ref,
            "flipped": False,
            "won": None,
            "destroyed_ref": None,
            "fizzled": True,
            "indestructible_prevented": False,
            "outcome": "fizzled",
        }
        sink._log(
            intent.actor,
            MOGG_ASSASSIN_EVENT,
            f"{MOGG_ASSASSIN_NAME}'s ability fizzled; both targets are illegal.",
            details,
        )
        return intent.actor, details

    won = _deterministic_flip_coin(
        sink,
        flipper=intent.actor,
        label=MOGG_ASSASSIN_NAME,
        salt=f"{intent.stack_ref}:{intent.controller_target_ref}:{intent.opponent_target_ref}",
        won_override=intent.won_override,
    )

    chosen_card = ctrl_target if won else opp_target
    chosen_legal = ctrl_legal if won else opp_legal
    chosen_ref = intent.controller_target_ref if won else intent.opponent_target_ref
    destroyed_ref: str | None = None
    indestructible_prevented = False

    if chosen_legal and chosen_card is not None:
        if _is_indestructible(chosen_card):
            indestructible_prevented = True
            outcome = "indestructible"
        else:
            _move_to_graveyard(sink, chosen_card, reason="permanent.destroyed")
            destroyed_ref = chosen_card.ref
            outcome = "destroyed_controller_choice" if won else "destroyed_opponent_choice"
    else:
        outcome = "chosen_target_illegal"

    details = {
        "actor": intent.actor,
        "source_ref": intent.source_ref,
        "stack_ref": intent.stack_ref,
        "controller_target_ref": intent.controller_target_ref,
        "opponent_actor": intent.opponent_actor,
        "opponent_target_ref": intent.opponent_target_ref,
        "flipped": True,
        "won": won,
        "selected_target_ref": chosen_ref,
        "destroyed_ref": destroyed_ref,
        "fizzled": False,
        "indestructible_prevented": indestructible_prevented,
        "outcome": outcome,
    }
    sink._log(
        intent.actor,
        MOGG_ASSASSIN_EVENT,
        f"{MOGG_ASSASSIN_NAME} coin flip {'won' if won else 'lost'} ({outcome}).",
        details,
    )
    return intent.actor, details


def _execute_planar_chaos_upkeep(sink: Any, intent: PlanarChaosUpkeepIntent) -> tuple[str, dict[str, Any]]:
    won = _deterministic_flip_coin(
        sink,
        flipper=intent.actor,
        label=f"{PLANAR_CHAOS_NAME}:upkeep",
        salt=intent.stack_ref,
        won_override=intent.won_override,
    )
    sacrificed = False
    source_card = _card_by_ref(sink, intent.source_ref)
    if not won and source_card is not None and source_card.zone == "battlefield":
        _move_to_graveyard(sink, source_card, reason="permanent.sacrificed")
        sacrificed = True

    outcome = "kept" if won else ("sacrificed" if sacrificed else "already_left")
    details = {
        "actor": intent.actor,
        "source_ref": intent.source_ref,
        "stack_ref": intent.stack_ref,
        "flipped": True,
        "won": won,
        "sacrificed": sacrificed,
        "outcome": outcome,
    }
    sink._log(
        intent.actor,
        PLANAR_CHAOS_UPKEEP_EVENT,
        f"{PLANAR_CHAOS_NAME} upkeep coin flip {'won' if won else 'lost'} ({outcome}).",
        details,
    )
    return intent.actor, details


def _execute_planar_chaos_cast(sink: Any, intent: PlanarChaosCastIntent) -> tuple[str, dict[str, Any]]:
    won = _deterministic_flip_coin(
        sink,
        flipper=intent.caster,
        label=f"{PLANAR_CHAOS_NAME}:cast",
        salt=f"{intent.stack_ref}:{intent.spell_stack_ref}",
        won_override=intent.won_override,
    )
    countered = False
    cant_be_countered = False
    stack_item = next(
        (row for row in sink.state.stack if row.ref == intent.spell_stack_ref),
        None,
    )

    if not won and stack_item is not None:
        item_ctx = getattr(stack_item, "context", None)
        if isinstance(item_ctx, Mapping) and item_ctx.get("cant_be_countered") is True:
            cant_be_countered = True
        else:
            sink.state.stack.remove(stack_item)
            card_ref = getattr(stack_item, "card_ref", None) or getattr(stack_item, "source_ref", None)
            card_obj_id = (
                getattr(stack_item, "card_object_id", None)
                or getattr(stack_item, "source_object_id", None)
            )
            card = None
            if card_obj_id and card_obj_id in sink.state.cards:
                card = sink.state.cards[card_obj_id]
            elif card_ref:
                card = _card_by_ref(sink, card_ref)
            if card is not None and card.zone == "stack":
                _move_to_graveyard(sink, card, reason="spell.countered")
            countered = True

    if won:
        outcome = "resolved_allowed"
    elif cant_be_countered:
        outcome = "cant_be_countered"
    elif countered:
        outcome = "countered"
    else:
        outcome = "spell_already_left_stack"

    details = {
        "actor": intent.actor,
        "caster": intent.caster,
        "source_ref": intent.source_ref,
        "stack_ref": intent.stack_ref,
        "spell_stack_ref": intent.spell_stack_ref,
        "flipped": True,
        "won": won,
        "countered": countered,
        "cant_be_countered": cant_be_countered,
        "outcome": outcome,
    }
    sink._log(
        intent.caster,
        PLANAR_CHAOS_CAST_EVENT,
        f"{PLANAR_CHAOS_NAME} cast coin flip by {intent.caster} {'won' if won else 'lost'} ({outcome}).",
        details,
    )
    return intent.caster, details


def execute_p2_b3_57_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, MoggAssassinIntent):
        return _execute_mogg_assassin(sink, intent)
    if isinstance(intent, PlanarChaosUpkeepIntent):
        return _execute_planar_chaos_upkeep(sink, intent)
    if isinstance(intent, PlanarChaosCastIntent):
        return _execute_planar_chaos_cast(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_57 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack-item effect binder (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b3_57_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    op = raw_effect.get("op")
    if raw_effect.get("p2_b3_57_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_57_version for op {op!r}")

    bound = dict(raw_effect)
    bound.setdefault("_actor", getattr(item, "controller", ""))
    bound.setdefault("_stack_ref", getattr(item, "ref", ""))

    source_ref = getattr(item, "source_ref", None)
    if not source_ref:
        src_obj_id = getattr(item, "source_object_id", None)
        if src_obj_id and src_obj_id in host.state.cards:
            source_ref = host.state.cards[src_obj_id].ref
    if source_ref:
        bound.setdefault("_source_ref", source_ref)

    item_ctx = getattr(item, "context", None)
    if not isinstance(item_ctx, Mapping):
        item_ctx = {}

    if op == MOGG_ASSASSIN_OP:
        targets = tuple(getattr(item, "targets", ()) or ())
        if len(targets) >= 1 and isinstance(targets[0], str) and targets[0]:
            bound.setdefault("controller_target_ref", targets[0])
            c_card = _card_by_ref(host, targets[0])
            if c_card is not None:
                bound.setdefault("opponent_actor", c_card.controller)
        if len(targets) >= 2 and isinstance(targets[1], str) and targets[1]:
            bound.setdefault("opponent_target_ref", targets[1])
        if "opponent_actor" in item_ctx and item_ctx["opponent_actor"]:
            bound.setdefault("opponent_actor", item_ctx["opponent_actor"])
        return bound

    if op == PLANAR_CHAOS_UPKEEP_OP:
        return bound

    if op == PLANAR_CHAOS_CAST_OP:
        caster = item_ctx.get("caster") or item_ctx.get("spell_controller") or item_ctx.get("player")
        if isinstance(caster, str) and caster:
            bound.setdefault("_caster", caster)
        spell_ref = item_ctx.get("spell_stack_ref") or item_ctx.get("stack_ref")
        if not spell_ref:
            targets = tuple(getattr(item, "targets", ()) or ())
            if len(targets) >= 1 and isinstance(targets[0], str) and targets[0]:
                spell_ref = targets[0]
        if isinstance(spell_ref, str) and spell_ref:
            bound.setdefault("_spell_stack_ref", spell_ref)
        return bound

    raise SemanticNodeError(f"Unsupported p2_b3_57 op: {op!r}")
