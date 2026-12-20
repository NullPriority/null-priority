"""Consolidated P2 Stage B runtime module: static_control_11_runtime.

Bundles: p2_b3_31_runtime, p2_b3_56_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
import random
from typing import Any, Mapping
from typing import Any, Callable, Mapping

from ..characteristic_evaluation import type_parts
from ..compiler.token_templates import PREDEFINED_TOKENS
from ..model import CardInstance, StackItem
from .semantic_runtime_helpers_01 import shared_find_card_ac293d47 as _find_card
from ..rules.random_selection import flip_fixed_coin
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_card_by_ref_974c62ad as _card_by_ref
from .semantic_runtime_helpers_02 import shared_is_token_a892f160 as _is_token
from .semantic_runtime_helpers_01 import shared_card_type_line_80ceb73c as _card_type_line
from .semantic_runtime_helpers_01 import shared_ensure_annotations_list_4cc3399d as _ensure_annotations_list


# === p2_b3_31_runtime ===
# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SANWELL_ORACLE_ID = "4884ad6c-2290-44fc-ab9e-6e6b75b2d69a"
SANWELL_NAME = "Sanwell, Avenger Ace"
SANWELL_PREVENT_TEMPLATE_ID = "p2-b3-31-sanwell-prevent-damage-v1"
SANWELL_TAP_EXILE_TEMPLATE_ID = "p2-b3-31-sanwell-tap-exile-v1"
SANWELL_PREVENT_CAPABILITY = "replacement.damage.sanwell_prevent_while_artifact_creature_attacking"
SANWELL_TAP_EXILE_CAPABILITY = "trigger.sanwell.becomes_tapped_exile_six_cast_vehicle_or_artifact_creature"
SANWELL_PREVENT_OP = "p2_b3_31_sanwell_prevent_damage"
SANWELL_TAP_EXILE_OP = "p2_b3_31_sanwell_tap_exile"
SANWELL_TAP_EXILE_HANDLER_ID = "choice.p2_b3_31.sanwell-tap-exile.v1"
SANWELL_EXILE_COUNT = 6

TERISIARES_DEVASTATION_ORACLE_ID = "03c1e376-1410-4321-90fe-a6997e8db85a"
TERISIARES_DEVASTATION_NAME = "Terisiare's Devastation"
TERISIARES_DEVASTATION_TEMPLATE_ID = "p2-b3-31-terisiares-devastation-v1"
TERISIARES_DEVASTATION_CAPABILITY = "spell.terisiares_devastation.lose_life_powerstones_minus_pt"
TERISIARES_DEVASTATION_OP = "p2_b3_31_terisiares_devastation"

POWERSTONE_TOKEN_DEF: dict[str, Any] = dict(PREDEFINED_TOKENS["powerstone token"].definition())

P2_B3_31_OPS: frozenset[str] = frozenset({
    SANWELL_PREVENT_OP,
    SANWELL_TAP_EXILE_OP,
    TERISIARES_DEVASTATION_OP,
})

# ---------------------------------------------------------------------------
# Characteristic helpers
# ---------------------------------------------------------------------------


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` for ``card``."""
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn(card)
            if isinstance(eff, Mapping):
                raw_tl = str(eff.get("type_line") or "")
                types, subtypes, supertypes = type_parts(raw_tl)
                t_set = {str(t).casefold() for t in types if t}
                s_set = {str(s).casefold() for s in subtypes if s}
                sup_set = {str(p).casefold() for p in supertypes if p}
                if eff.get("types"):
                    t_set |= {str(t).casefold() for t in eff["types"] if t}
                if eff.get("subtypes"):
                    s_set |= {str(s).casefold() for s in eff["subtypes"] if s}
                if eff.get("supertypes"):
                    sup_set |= {str(p).casefold() for p in eff["supertypes"] if p}
                if t_set or s_set:
                    return t_set, s_set, sup_set
        except Exception:
            pass

    anns = getattr(card, "annotations", None)
    if isinstance(anns, Mapping):
        t_set = {str(t).casefold() for t in (anns.get("types") or ()) if t}
        s_set = {str(s).casefold() for s in (anns.get("subtypes") or ()) if s}
        sup_set = {str(p).casefold() for p in (anns.get("supertypes") or ()) if p}
        tl = str(anns.get("type_line") or "")
        if tl:
            types, subtypes, supertypes = type_parts(tl)
            t_set |= {str(t).casefold() for t in types if t}
            s_set |= {str(s).casefold() for s in subtypes if s}
            sup_set |= {str(p).casefold() for p in supertypes if p}
        if t_set or s_set:
            return t_set, s_set, sup_set

    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        t_set = {str(t).casefold() for t in (chars.get("types") or ()) if t}
        s_set = {str(s).casefold() for s in (chars.get("subtypes") or ()) if s}
        sup_set = {str(p).casefold() for p in (chars.get("supertypes") or ()) if p}
        tl = str(chars.get("type_line") or "")
        if tl:
            types, subtypes, supertypes = type_parts(tl)
            t_set |= {str(t).casefold() for t in types if t}
            s_set |= {str(s).casefold() for s in subtypes if s}
            sup_set |= {str(p).casefold() for p in supertypes if p}
        if t_set or s_set:
            return t_set, s_set, sup_set

    card_db = getattr(host, "card_db", None)
    if card_db is not None and not getattr(card, "is_token", False):
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name and hasattr(card_db, "lookup"):
            try:
                rec = card_db.lookup(str(name))
                if rec is not None:
                    tl = str(getattr(rec, "type_line", "") or "")
                    if tl:
                        types, subtypes, supertypes = type_parts(tl)
                        return (
                            {str(t).casefold() for t in types if t},
                            {str(s).casefold() for s in subtypes if s},
                            {str(p).casefold() for p in supertypes if p},
                        )
            except Exception:
                pass
    return set(), set(), set()


def _is_artifact(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return "artifact" in types


def _is_creature(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return "creature" in types


def _is_artifact_creature(host: Any, card: Any) -> bool:
    types, _, _ = _card_type_parts(host, card)
    return "artifact" in types and "creature" in types


def is_vehicle_or_artifact_creature(host: Any, card: Any) -> bool:
    """Return True if ``card`` is a Vehicle or an artifact creature."""
    types, subtypes, _ = _card_type_parts(host, card)
    return "vehicle" in subtypes or ("artifact" in types and "creature" in types)


def is_vehicle_or_artifact_creature_row(row: Any) -> bool:
    """Return True if a choice query row represents a Vehicle or artifact creature."""
    tl = str(getattr(row, "type_line", "") or "")
    types, subtypes, _ = type_parts(tl) if tl else ((), (), ())
    t_set = {str(t).casefold() for t in types if t}
    s_set = {str(s).casefold() for s in subtypes if s}
    raw_types = getattr(row, "types", None)
    if raw_types:
        t_set |= {str(t).casefold() for t in raw_types if t}
    raw_subtypes = getattr(row, "subtypes", None)
    if raw_subtypes:
        s_set |= {str(s).casefold() for s in raw_subtypes if s}
    return "vehicle" in s_set or ("artifact" in t_set and "creature" in t_set)




def _attacking_refs(state: Any) -> set[str]:
    """Collect refs/object_ids of all currently attacking creatures from ``state``."""
    attackers: set[str] = set()
    combat = getattr(state, "combat", None)
    if combat is not None:
        raw = getattr(combat, "attackers", None)
        if isinstance(raw, Mapping):
            for k in raw.keys():
                attackers.add(str(k))
        elif raw is not None:
            for item in raw:
                if isinstance(item, Mapping):
                    ref = item.get("attacker") or item.get("ref") or item.get("object_id")
                    if ref:
                        attackers.add(str(ref))
                elif hasattr(item, "ref"):
                    attackers.add(str(item.ref))
                    if hasattr(item, "object_id"):
                        attackers.add(str(item.object_id))
                else:
                    attackers.add(str(item))
    return attackers


def _is_card_attacking(state: Any, card: Any, attacking: set[str] | None = None) -> bool:
    if getattr(card, "attacking", False):
        return True
    refs = attacking if attacking is not None else _attacking_refs(state)
    return str(card.ref) in refs or str(card.object_id) in refs


# ---------------------------------------------------------------------------
# Sanwell, Avenger Ace helpers
# ---------------------------------------------------------------------------


def sanwell_controls_attacking_artifact_creature(host: Any, controller: str) -> bool:
    """Return True if ``controller`` controls any attacking artifact creature."""
    attacking = _attacking_refs(host.state)
    for card in host.state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        if card.controller != controller:
            continue
        if _is_card_attacking(host.state, card, attacking) and _is_artifact_creature(host, card):
            return True
    return False


def sanwell_should_prevent_damage(host: Any, card: Any) -> bool:
    """Return True when Sanwell's static damage prevention ability is active."""
    if card is None or card.zone != "battlefield" or getattr(card, "phased_out", False):
        return False
    return sanwell_controls_attacking_artifact_creature(host, card.controller)


def resolve_sanwell_damage_prevention(
    sink: Any,
    card: Any,
    damage_amount: int,
    *,
    preventable: bool = True,
) -> dict[str, Any]:
    """Apply Sanwell's static damage prevention replacement effect."""
    if damage_amount <= 0:
        return {
            "damage_prevented": 0,
            "damage_remaining": 0,
            "active": False,
        }
    active = sanwell_should_prevent_damage(sink, card)
    if not active:
        return {
            "damage_prevented": 0,
            "damage_remaining": damage_amount,
            "active": False,
        }

    prevented = damage_amount if preventable else 0
    remaining = 0 if preventable else damage_amount

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            card.controller,
            "damage.prevented",
            (
                f"{SANWELL_NAME} prevented {prevented} damage while an artifact creature attacks."
                if preventable
                else f"{SANWELL_NAME} could not prevent {damage_amount} unpreventable damage."
            ),
            {
                "object": card.ref,
                "damage_amount": damage_amount,
                "damage_prevented": prevented,
                "damage_remaining": remaining,
                "active": True,
                "preventable": preventable,
                "reason": SANWELL_NAME,
            },
            importance=1,
            changed_objects=[card.object_id],
        )

    return {
        "damage_prevented": prevented,
        "damage_remaining": remaining,
        "active": True,
    }


def _sanwell_deterministic_rng(state: Any, actor: str, stack_ref: str) -> random.Random:
    config = getattr(state, "config", None)
    seed = getattr(config, "seed", 0)
    turn_seq = getattr(state, "turn_sequence", 0)
    rev = getattr(state, "revision", 0)
    return random.Random(f"sanwell:{seed}:{turn_seq}:{rev}:{actor}:{stack_ref}")


# ---------------------------------------------------------------------------
# Terisiare's Devastation helpers
# ---------------------------------------------------------------------------


def count_controlled_artifacts(host: Any, controller: str) -> int:
    """Count non-phased-out Artifact permanents controlled by ``controller``."""
    count = 0
    for card in host.state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        if card.controller != controller:
            continue
        if _is_artifact(host, card):
            count += 1
    return count


def _create_tapped_powerstone_tokens(
    sink: Any,
    actor: str,
    count: int,
    *,
    stack_ref: str,
    reason: str = TERISIARES_DEVASTATION_NAME,
) -> list[str]:
    """Create ``count`` tapped Powerstone tokens under ``actor``'s control."""
    if count <= 0:
        return []
    created_refs: list[str] = []
    player = sink.state.players[actor]
    battlefield = player.zones["battlefield"]
    for idx in range(count):
        sink.state.object_sequence = int(getattr(sink.state, "object_sequence", 0)) + 1
        obj_seq = sink.state.object_sequence
        object_id = f"token-powerstone-{obj_seq}"
        ref = f"{actor}:powerstone:{obj_seq}"
        token = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=None,
            printed_name=str(POWERSTONE_TOKEN_DEF["name"]),
            owner=actor,
            controller=actor,
            zone="battlefield",
            is_token=True,
            tapped=True,
            annotations={
                "name": str(POWERSTONE_TOKEN_DEF["name"]),
                "type_line": str(POWERSTONE_TOKEN_DEF["type_line"]),
                "types": ["Artifact"],
                "subtypes": ["Powerstone"],
                "supertypes": [],
                "colors": [],
                "oracle_text": str(POWERSTONE_TOKEN_DEF["display_text"]),
                "activated_ability_profile": str(POWERSTONE_TOKEN_DEF["activated_ability_profile"]),
            },
        )
        sink.state.cards[object_id] = token
        battlefield.append(object_id)
        created_refs.append(ref)

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            "token.created",
            f"{actor} created {len(created_refs)} tapped Powerstone token(s) ({reason}).",
            {
                "count": len(created_refs),
                "token_name": "Powerstone",
                "tapped": True,
                "refs": created_refs,
                "stack_ref": stack_ref,
                "reason": reason,
            },
            importance=1,
            changed_objects=[
                cid for cid, c in sink.state.cards.items() if c.ref in set(created_refs)
            ],
        )
    return created_refs


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SanwellPreventDamageIntent:
    actor: str
    stack_ref: str
    object_ref: str
    damage_amount: int
    preventable: bool = True
    reason: str = SANWELL_NAME


@dataclass(frozen=True, slots=True)
class SanwellTapExileIntent:
    actor: str
    stack_ref: str
    chosen_ref: str | None = None
    exile_count: int = SANWELL_EXILE_COUNT
    reason: str = SANWELL_NAME


@dataclass(frozen=True, slots=True)
class TerisiaresDevastationIntent:
    actor: str
    stack_ref: str
    x_value: int = 0
    reason: str = TERISIARES_DEVASTATION_NAME


P2_B3_31_INTENT_TYPES = (
    SanwellPreventDamageIntent,
    SanwellTapExileIntent,
    TerisiaresDevastationIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def bind_p2_b3_31_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_31_*`` raw effects from a resolving StackItem to intents."""
    del host
    op = raw_effect.get("op")
    if op == SANWELL_PREVENT_OP:
        obj_ref = str(
            raw_effect.get("object_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "card_object_id", None)
            or getattr(item, "source_ref", None)
            or item.ref
        )
        amount = int(raw_effect.get("damage_amount", 0))
        preventable = bool(raw_effect.get("preventable", True))
        return SanwellPreventDamageIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            object_ref=obj_ref,
            damage_amount=amount,
            preventable=preventable,
            reason=SANWELL_NAME,
        )
    if op == SANWELL_TAP_EXILE_OP:
        chosen_raw = raw_effect.get("chosen_ref")
        chosen_ref = str(chosen_raw) if chosen_raw else None
        return SanwellTapExileIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            chosen_ref=chosen_ref,
            exile_count=int(raw_effect.get("exile_count", SANWELL_EXILE_COUNT)),
            reason=SANWELL_NAME,
        )
    if op == TERISIARES_DEVASTATION_OP:
        raw_x = raw_effect.get("x_value")
        if raw_x is None:
            raw_x = getattr(item, "x_value", 0)
        x_val = max(0, int(raw_x or 0))
        return TerisiaresDevastationIntent(
            actor=str(item.controller),
            stack_ref=str(item.ref),
            x_value=x_val,
            reason=TERISIARES_DEVASTATION_NAME,
        )
    return None


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_sanwell_prevent_damage_intent(
    sink: Any,
    intent: SanwellPreventDamageIntent,
) -> dict[str, Any]:
    card = _find_card(sink, intent.object_ref)
    if card is None:
        return {
            "damage_prevented": 0,
            "damage_remaining": max(0, intent.damage_amount),
            "active": False,
            "skipped": "card_not_found",
        }
    return resolve_sanwell_damage_prevention(
        sink,
        card,
        intent.damage_amount,
        preventable=intent.preventable,
    )


def execute_sanwell_tap_exile_intent(
    sink: Any,
    intent: SanwellTapExileIntent,
) -> dict[str, Any]:
    """Resolve Sanwell's ``becomes tapped`` trigger.

    1. Exile the top ``intent.exile_count`` cards (up to 6) of ``actor``'s library.
    2. If ``intent.chosen_ref`` is an eligible Vehicle or artifact creature among
       those exiled cards, cast it onto the stack.
    3. Put the remaining exiled cards on the bottom of ``actor``'s library in a
       deterministic random order.
    """
    player = sink.state.players.get(intent.actor)
    if player is None:
        return {"exiled_refs": [], "cast_ref": None, "bottom_refs": [], "skipped": "player_not_found"}

    library = player.zones["library"]
    exile_n = min(max(0, intent.exile_count), len(library))
    if exile_n == 0:
        return {"exiled_refs": [], "cast_ref": None, "bottom_refs": []}

    top_object_ids = list(library[-exile_n:])
    exiled_cards: list[Any] = []
    for oid in reversed(top_object_ids):
        card = sink.state.cards.get(oid)
        if card is None:
            continue
        sink.move_card(card.object_id, "exile", exiling_controller=intent.actor)
        exiled_cards.append(card)

    exiled_refs = [c.ref for c in exiled_cards]
    cast_ref: str | None = None
    remaining_cards = list(exiled_cards)

    if intent.chosen_ref:
        chosen_card = next((c for c in exiled_cards if c.ref == intent.chosen_ref), None)
        if chosen_card is not None and is_vehicle_or_artifact_creature(sink, chosen_card):
            sink.move_card(chosen_card.object_id, "stack")
            sink.state.stack_sequence = int(getattr(sink.state, "stack_sequence", 0)) + 1
            stack_id = f"stack-{sink.state.stack_sequence}"
            stack_item = StackItem(
                ref=f"stack:{sink.state.stack_sequence}",
                stack_id=stack_id,
                label=str(getattr(chosen_card, "printed_name", None) or chosen_card.ref),
                kind="spell",
                controller=intent.actor,
                card_object_id=chosen_card.object_id,
            )
            sink.state.stack.append(stack_item)
            cast_ref = chosen_card.ref
            remaining_cards = [c for c in exiled_cards if c.object_id != chosen_card.object_id]

    rng = _sanwell_deterministic_rng(sink.state, intent.actor, intent.stack_ref)
    rng.shuffle(remaining_cards)

    # Put remaining cards on the bottom of library (index 0 is bottom).
    bottom_refs: list[str] = []
    for card in remaining_cards:
        sink.move_card(card.object_id, "library")
        # Ensure moved card lands at the bottom (index 0)
        lib = player.zones["library"]
        if card.object_id in lib:
            lib.remove(card.object_id)
            lib.insert(0, card.object_id)
        bottom_refs.append(card.ref)

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            intent.actor,
            "trigger.sanwell_tap_exile",
            (
                f"{SANWELL_NAME} exiled {len(exiled_refs)} card(s), "
                f"cast {cast_ref or 'none'}, and put {len(bottom_refs)} on the bottom in a random order."
            ),
            {
                "exiled_refs": exiled_refs,
                "cast_ref": cast_ref,
                "bottom_refs": bottom_refs,
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[c.object_id for c in exiled_cards],
        )

    return {
        "exiled_refs": exiled_refs,
        "cast_ref": cast_ref,
        "bottom_refs": bottom_refs,
    }


def execute_terisiares_devastation_intent(
    sink: Any,
    intent: TerisiaresDevastationIntent,
) -> dict[str, Any]:
    """Resolve Terisiare's Devastation.

    1. Controller loses X life.
    2. Controller creates X tapped Powerstone tokens.
    3. Count artifacts controlled by controller (including newly created Powerstones).
    4. All creatures currently on the battlefield get -N/-N until end of turn (CR 611.2c).
    """
    player = sink.state.players.get(intent.actor)
    if player is None:
        return {
            "x_value": intent.x_value,
            "life_lost": 0,
            "powerstones_created": [],
            "artifact_count": 0,
            "affected_creatures": [],
            "skipped": "player_not_found",
        }

    x_val = max(0, int(intent.x_value))

    # 1. Lose X life
    life_lost = 0
    if x_val > 0:
        player.life -= x_val
        life_lost = x_val
        log_fn = getattr(sink, "_log", None)
        if callable(log_fn):
            log_fn(
                intent.actor,
                "life.lose",
                f"{intent.actor} loses {x_val} life ({intent.reason}).",
                {"player": intent.actor, "amount": x_val, "life": player.life, "reason": intent.reason},
                importance=1,
                changed_players=[intent.actor],
            )

    # 2. Create X tapped Powerstone tokens
    created_refs = _create_tapped_powerstone_tokens(
        sink,
        intent.actor,
        x_val,
        stack_ref=intent.stack_ref,
        reason=intent.reason,
    )

    # 3. Count all artifacts controlled by actor AFTER Powerstones enter
    artifact_count = count_controlled_artifacts(sink, intent.actor)

    # 4. CR 611.2c: lock in creatures currently on the battlefield for -N/-N until EOT
    affected_refs: list[str] = []
    if artifact_count > 0:
        delta = -artifact_count
        turn_seq = int(getattr(sink.state, "turn_sequence", 0))
        for card in list(sink.state.cards.values()):
            if card.zone != "battlefield" or getattr(card, "phased_out", False):
                continue
            if not _is_creature(sink, card):
                continue
            affected_refs.append(card.ref)
            sink.state.annotations.append({
                "kind": "pt_modifier",
                "layer": "7c",
                "object_id": card.object_id,
                "object_ref": card.ref,
                "power_delta": delta,
                "toughness_delta": delta,
                "duration": "end_of_turn",
                "turn_sequence": turn_seq,
                "source": intent.reason,
                "controller": intent.actor,
            })

    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            intent.actor,
            "spell.terisiares_devastation",
            (
                f"{TERISIARES_DEVASTATION_NAME} (X={x_val}): lost {life_lost} life, "
                f"created {len(created_refs)} tapped Powerstone token(s), "
                f"gave {len(affected_refs)} creature(s) -{artifact_count}/-{artifact_count} until end of turn."
            ),
            {
                "x_value": x_val,
                "life_lost": life_lost,
                "powerstones_created": created_refs,
                "artifact_count": artifact_count,
                "affected_creatures": affected_refs,
                "reason": intent.reason,
            },
            importance=1,
            changed_players=[intent.actor] if life_lost > 0 else [],
        )

    return {
        "x_value": x_val,
        "life_lost": life_lost,
        "powerstones_created": created_refs,
        "artifact_count": artifact_count,
        "affected_creatures": affected_refs,
    }


def execute_p2_b3_31_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, SanwellPreventDamageIntent):
        return execute_sanwell_prevent_damage_intent(sink, intent)
    if isinstance(intent, SanwellTapExileIntent):
        return execute_sanwell_tap_exile_intent(sink, intent)
    if isinstance(intent, TerisiaresDevastationIntent):
        return execute_terisiares_devastation_intent(sink, intent)
    raise TypeError(f"Unsupported p2-b3-31 intent: {type(intent).__name__}")


P2_B3_31_HANDLERS: tuple[Any, ...] = ()


# === p2_b3_56_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KRARKS_THUMB_ORACLE_ID = "a97c8482-775c-4f11-9872-25b4f9bfcb1a"
KRARKS_THUMB_NAME = "Krark's Thumb"
KRARKS_THUMB_CAPABILITY = "replacement.krarks_thumb.flip_two_ignore_one"
KRARKS_THUMB_TEMPLATE_ID = "p2-b3-56-krarks-thumb-flip-replacement-v1"
KRARKS_THUMB_OP = "p2_b3_56_krarks_thumb_flip_replacement"
KRARKS_THUMB_HANDLER_ID = "choice.p2_b3_56.krarks_thumb_flip_replacement.v1"
KRARKS_THUMB_REPLACED_EVENT = "p2.b3_56.krarks_thumb.replaced"

MIRROR_MARCH_ORACLE_ID = "945eaa8b-0ba5-45a6-a02a-763e5bfe3af8"
MIRROR_MARCH_NAME = "Mirror March"
MIRROR_MARCH_CAPABILITY = "trigger.mirror_march.nontoken_etb_coin_copy_haste"
MIRROR_MARCH_TEMPLATE_ID = "p2-b3-56-mirror-march-etb-trigger-v1"
MIRROR_MARCH_OP = "p2_b3_56_mirror_march_etb_trigger"
MIRROR_MARCH_HANDLER_ID = "choice.p2_b3_56.mirror_march_etb_trigger.v1"
MIRROR_MARCH_RESOLVED_EVENT = "p2.b3_56.mirror_march.resolved"
MIRROR_MARCH_EXILED_EVENT = "p2.b3_56.mirror_march.tokens_exiled"
MIRROR_MARCH_DELAYED_EXILE_KIND = "mirror_march_delayed_exile"
MAX_MIRROR_MARCH_FLIPS = 64

P2_B3_56_ORACLE_IDS: dict[str, str] = {
    KRARKS_THUMB_NAME: KRARKS_THUMB_ORACLE_ID,
    MIRROR_MARCH_NAME: MIRROR_MARCH_ORACLE_ID,
}

P2_B3_56_OPS: frozenset[str] = frozenset(
    {
        KRARKS_THUMB_OP,
        MIRROR_MARCH_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------



def _card_on_battlefield(state: Any, card: Any) -> bool:
    if card is None:
        return False
    oid = getattr(card, "object_id", None)
    controller = getattr(card, "controller", None)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping) and controller in players:
        bf = players[controller].zones.get("battlefield")
        if bf is not None and oid is not None and oid in bf:
            return True
    return getattr(card, "zone", None) == "battlefield"






def _card_record(host: Any, card: Any) -> Any | None:
    db = getattr(host, "db", None)
    if db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if oid:
        try:
            rec = db.by_oracle_id(oid)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None)
    if name:
        try:
            return db.lookup(name)
        except Exception:
            pass
    return None


def _get_seed(sink: Any) -> Any:
    state = getattr(sink, "state", None)
    cfg = getattr(state, "config", None) or getattr(sink, "config", None)
    return getattr(cfg, "seed", 0)


def _emit_event(
    sink: Any,
    event_code: str,
    summary: str,
    details: dict[str, Any],
    *,
    actor: str,
    importance: int = 2,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, event_code, summary, dict(details), importance=importance)




def _is_krarks_thumb(card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "oracle_id", None) == KRARKS_THUMB_ORACLE_ID:
        return True
    return getattr(card, "printed_name", None) == KRARKS_THUMB_NAME


def count_krarks_thumbs(state: Any, controller: str) -> int:
    """Count Krark's Thumbs on the battlefield controlled by ``controller``."""
    count = 0
    for card in state.cards.values():
        if getattr(card, "controller", None) != controller:
            continue
        if not _card_on_battlefield(state, card):
            continue
        if _is_krarks_thumb(card):
            count += 1
    return count


def krarks_thumb_flip_count(state: Any, controller: str) -> int:
    """Return how many coins ``controller`` flips for each coin-flip event (2^k)."""
    return 1 << count_krarks_thumbs(state, controller)


def sample_coins_with_krarks_thumb(
    *,
    seed: Any,
    instruction_key: str,
    seat: str,
    thumb_count: int = 0,
    sampler: Callable[..., bool] = flip_fixed_coin,
) -> tuple[bool, ...]:
    """Sample 2^thumb_count coins deterministically for one coin-flip event."""
    if thumb_count < 0:
        raise SemanticNodeError("thumb_count must be non-negative")
    if thumb_count == 0:
        return (bool(sampler(seed=seed, instruction_key=instruction_key, seat=seat)),)
    num_coins = 1 << thumb_count
    return tuple(
        bool(
            sampler(
                seed=seed,
                instruction_key=f"{instruction_key}|thumb:{idx}",
                seat=seat,
            )
        )
        for idx in range(num_coins)
    )


def resolve_krarks_thumb_choice(
    flips: tuple[bool, ...],
    kept_index: int,
) -> tuple[bool, tuple[int, ...]]:
    """Select ``flips[kept_index]`` and return ``(kept_won, ignored_indices)``."""
    if not flips:
        raise SemanticNodeError("Cannot resolve Krark's Thumb choice with no flips")
    if not (0 <= kept_index < len(flips)):
        raise SemanticNodeError(
            f"Invalid kept_index {kept_index} for {len(flips)} flips"
        )
    ignored = tuple(i for i in range(len(flips)) if i != kept_index)
    return bool(flips[kept_index]), ignored


def is_nontoken_creature_controlled_by(host: Any, card: Any, actor: str) -> bool:
    """Return True iff ``card`` is a nontoken creature controlled by ``actor``."""
    if card is None:
        return False
    if getattr(card, "controller", None) != actor:
        return False
    if _is_token(card):
        return False
    tl = _card_type_line(host, card)
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in {str(t).lower() for t in types}


def _parse_int_stat(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        try:
            return int(stripped)
        except ValueError:
            return default
    return default


def snapshot_creature_characteristics(host: Any, card: Any) -> dict[str, Any]:
    """Snapshot copiable characteristics of ``card`` for Mirror March token copy,
    with ``Haste`` added.
    """
    rec = _card_record(host, card)
    ann = getattr(card, "annotations", None)
    ann_map = ann if isinstance(ann, Mapping) else {}

    name = str(
        getattr(card, "printed_name", None)
        or (getattr(rec, "name", None) if rec is not None else None)
        or "Creature"
    )
    oracle_id = getattr(card, "oracle_id", None) or (
        getattr(rec, "oracle_id", None) if rec is not None else None
    )
    raw_tl = _card_type_line(host, card) or (
        str(getattr(rec, "type_line", "")) if rec is not None else "Creature"
    )
    types, subtypes, supertypes = type_parts(raw_tl)
    if "creature" not in {str(t).lower() for t in types}:
        types = {*types, "creature"}
    token_tl = raw_tl if raw_tl.startswith("Token ") else f"Token {raw_tl}"

    power_raw = ann_map.get("power")
    if power_raw is None and rec is not None:
        power_raw = getattr(rec, "power", None)
    toughness_raw = ann_map.get("toughness")
    if toughness_raw is None and rec is not None:
        toughness_raw = getattr(rec, "toughness", None)

    colors_raw = ann_map.get("colors")
    if colors_raw is None and rec is not None:
        colors_raw = getattr(rec, "colors", None)
    colors = list(colors_raw) if isinstance(colors_raw, (list, tuple)) else []

    mana_cost = str(
        ann_map.get("mana_cost")
        or (getattr(rec, "mana_cost", None) if rec is not None else None)
        or ""
    )
    mana_value = _parse_int_stat(
        ann_map.get("mana_value")
        if ann_map.get("mana_value") is not None
        else (getattr(rec, "mana_value", 0) if rec is not None else 0),
        0,
    )

    kw_raw = ann_map.get("keywords")
    if kw_raw is None and rec is not None:
        kw_raw = getattr(rec, "keywords", None)
    keywords = [str(k) for k in kw_raw] if isinstance(kw_raw, (list, tuple, set)) else []
    if not any(k.lower() == "haste" for k in keywords):
        keywords.append("Haste")

    oracle_text = str(
        ann_map.get("oracle_text")
        or (getattr(rec, "oracle_text", None) if rec is not None else None)
        or ""
    )

    return {
        "name": name,
        "oracle_id": oracle_id,
        "type_line": token_tl,
        "types": list(types),
        "subtypes": list(subtypes),
        "supertypes": list(supertypes),
        "colors": colors,
        "power": _parse_int_stat(power_raw, 0),
        "toughness": _parse_int_stat(toughness_raw, 0),
        "mana_cost": mana_cost,
        "mana_value": mana_value,
        "keywords": keywords,
        "oracle_text": oracle_text,
    }


def simulate_mirror_march_flips(
    *,
    seed: Any,
    instruction_key: str,
    seat: str,
    thumb_count: int = 0,
    keep_outcome: str = "win",
    max_flips: int = MAX_MIRROR_MARCH_FLIPS,
    sampler: Callable[..., bool] = flip_fixed_coin,
) -> tuple[int, tuple[dict[str, Any], ...]]:
    """Run Mirror March's flip-until-you-lose loop with Krark's Thumb support.

    Returns ``(won_count, flip_records)``.
    """
    won_count = 0
    records: list[dict[str, Any]] = []
    for flip_index in range(max_flips):
        coins = sample_coins_with_krarks_thumb(
            seed=seed,
            instruction_key=f"{instruction_key}|flip:{flip_index}",
            seat=seat,
            thumb_count=thumb_count,
            sampler=sampler,
        )
        if len(coins) == 1:
            kept_index = 0
        elif keep_outcome == "lose" and False in coins:
            kept_index = coins.index(False)
        elif True in coins:
            kept_index = coins.index(True)
        else:
            kept_index = 0
        won, ignored = resolve_krarks_thumb_choice(coins, kept_index)
        records.append(
            {
                "flip_index": flip_index,
                "coins": list(coins),
                "kept_index": kept_index,
                "ignored_indices": list(ignored),
                "won": won,
                "thumb_count": thumb_count,
            }
        )
        if won:
            won_count += 1
        else:
            break
    return won_count, tuple(records)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KrarksThumbFlipReplacementIntent:
    """Apply Krark's Thumb replacement to a single coin flip event."""

    actor: str
    source_ref: str
    instruction_key: str
    flips: tuple[bool, ...]
    kept_index: int
    reason: str = "Krark's Thumb coin flip replacement"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("KrarksThumbFlipReplacementIntent requires actor")
        if not self.flips:
            raise SemanticNodeError("KrarksThumbFlipReplacementIntent requires flips")
        if not (0 <= self.kept_index < len(self.flips)):
            raise SemanticNodeError(
                f"KrarksThumbFlipReplacementIntent invalid kept_index: {self.kept_index}"
            )


@dataclass(frozen=True, slots=True)
class MirrorMarchEtbTriggerIntent:
    """Resolve Mirror March's ETB trigger: create hasty token copies for each
    won flip and register the delayed end-step exile trigger.
    """

    actor: str
    source_ref: str
    target_creature_ref: str
    won_count: int
    flip_records: tuple[tuple[str, Any], ...] = ()
    token_characteristics: tuple[tuple[str, Any], ...] = ()
    instruction_key: str = ""
    thumb_count: int = 0
    reason: str = "Mirror March ETB trigger"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("MirrorMarchEtbTriggerIntent requires actor")
        if self.won_count < 0:
            raise SemanticNodeError("MirrorMarchEtbTriggerIntent won_count must be >= 0")


P2_B3_56_INTENT_TYPES = (
    KrarksThumbFlipReplacementIntent,
    MirrorMarchEtbTriggerIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_56_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, KrarksThumbFlipReplacementIntent):
        return intent.actor, _execute_krarks_thumb_flip_replacement(sink, intent)
    if isinstance(intent, MirrorMarchEtbTriggerIntent):
        return intent.actor, _execute_mirror_march_etb_trigger(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_56 intent: {type(intent).__name__}")


def _execute_krarks_thumb_flip_replacement(
    sink: Any, intent: KrarksThumbFlipReplacementIntent
) -> dict[str, Any]:
    kept_won, ignored_indices = resolve_krarks_thumb_choice(
        intent.flips, intent.kept_index
    )
    details = {
        "player": intent.actor,
        "source_ref": intent.source_ref,
        "instruction_key": intent.instruction_key,
        "flips": list(intent.flips),
        "kept_index": intent.kept_index,
        "ignored_indices": list(ignored_indices),
        "won": kept_won,
    }
    _emit_event(
        sink,
        KRARKS_THUMB_REPLACED_EVENT,
        f"{KRARKS_THUMB_NAME} replaced {intent.actor}'s flip: flipped {len(intent.flips)} coins, kept index {intent.kept_index} ({'won' if kept_won else 'lost'}).",
        details,
        actor=intent.actor,
    )
    _emit_event(
        sink,
        "coin.flip",
        f"{intent.actor} flipped a coin and {'won' if kept_won else 'lost'}.",
        {"player": intent.actor, "won": kept_won, "source_ref": intent.source_ref},
        actor=intent.actor,
    )
    return details


def _execute_mirror_march_etb_trigger(
    sink: Any, intent: MirrorMarchEtbTriggerIntent
) -> dict[str, Any]:
    from ..token_creation import create_tokens

    target = _card_by_ref(sink, intent.target_creature_ref)
    if intent.token_characteristics:
        chars = dict(intent.token_characteristics)
    elif target is not None:
        chars = snapshot_creature_characteristics(sink, target)
    else:
        _emit_event(
            sink,
            MIRROR_MARCH_RESOLVED_EVENT,
            f"{MIRROR_MARCH_NAME} found no entering creature characteristics to copy.",
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "target_ref": intent.target_creature_ref,
                "won_count": 0,
                "token_refs": [],
                "skipped_reason": "no_characteristics",
            },
            actor=intent.actor,
        )
        return {"won_count": 0, "token_refs": [], "skipped_reason": "no_characteristics"}

    # Ensure Haste is always present on the copied characteristics
    kws = list(chars.get("keywords") or [])
    if not any(str(k).lower() == "haste" for k in kws):
        kws.append("Haste")
    chars["keywords"] = kws

    flip_list = [dict(rec) if isinstance(rec, Mapping) else {"raw": rec} for rec in intent.flip_records]
    for rec in flip_list:
        if "won" in rec:
            _emit_event(
                sink,
                "coin.flip",
                f"{intent.actor} flipped a coin for {MIRROR_MARCH_NAME} and {'won' if rec['won'] else 'lost'}.",
                {
                    "player": intent.actor,
                    "won": bool(rec["won"]),
                    "source_ref": intent.source_ref,
                    "flip_index": rec.get("flip_index", 0),
                    "thumb_count": intent.thumb_count,
                },
                actor=intent.actor,
            )

    token_refs: tuple[str, ...] = ()
    delayed_exile_id: str | None = None
    if intent.won_count > 0:
        token_name = str(chars.get("name") or "Creature")
        created_refs = create_tokens(
            sink,
            intent.actor,
            name=token_name,
            quantity=intent.won_count,
            tapped=False,
            characteristics=dict(chars),
            reason=intent.reason,
        )
        token_refs = tuple(str(r) for r in created_refs)
        for ref in token_refs:
            tok = _card_by_ref(sink, ref)
            if tok is not None:
                if not isinstance(getattr(tok, "annotations", None), dict):
                    tok.annotations = {}
                tok.annotations["is_token"] = True
                tok.annotations["has_haste"] = True
                tok.annotations["summoning_sick"] = False
                tok.annotations["mirror_march_source_ref"] = intent.source_ref
                tok.annotations["copied_from_ref"] = intent.target_creature_ref
                existing_kws = list(tok.annotations.get("keywords") or [])
                if not any(str(k).lower() == "haste" for k in existing_kws):
                    existing_kws.append("Haste")
                tok.annotations["keywords"] = existing_kws
                for key in ("power", "toughness", "type_line", "colors", "mana_cost", "mana_value", "oracle_text"):
                    if key in chars and key not in tok.annotations:
                        tok.annotations[key] = chars[key]

        anns = _ensure_annotations_list(sink.state)
        turn_seq = getattr(sink.state, "turn_sequence", 0)
        delayed_exile_id = f"mirror_march_exile:{intent.source_ref}:{turn_seq}:{len(anns)}"
        anns.append(
            {
                "kind": MIRROR_MARCH_DELAYED_EXILE_KIND,
                "id": delayed_exile_id,
                "source_ref": intent.source_ref,
                "controller": intent.actor,
                "token_refs": list(token_refs),
                "created_turn": turn_seq,
                "resolved": False,
            }
        )

    result = {
        "controller": intent.actor,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_creature_ref,
        "won_count": intent.won_count,
        "thumb_count": intent.thumb_count,
        "token_refs": list(token_refs),
        "delayed_exile_id": delayed_exile_id,
        "flips": flip_list,
    }
    _emit_event(
        sink,
        MIRROR_MARCH_RESOLVED_EVENT,
        f"{MIRROR_MARCH_NAME} won {intent.won_count} flip(s) and created {len(token_refs)} token cop(ies) with haste.",
        result,
        actor=intent.actor,
    )
    return result


def execute_mirror_march_end_step_exile(
    sink: Any,
    *,
    controller: str | None = None,
    delayed_exile_id: str | None = None,
) -> dict[str, Any]:
    """Execute pending Mirror March delayed exile triggers at the beginning of
    the next end step. Moves each token still on the battlefield to exile.
    """
    state = sink.state
    anns = _ensure_annotations_list(state)
    exiled_refs: list[str] = []
    skipped_refs: list[str] = []
    resolved_ids: list[str] = []

    for entry in anns:
        if not isinstance(entry, dict):
            continue
        if entry.get("kind") != MIRROR_MARCH_DELAYED_EXILE_KIND:
            continue
        if entry.get("resolved"):
            continue
        if controller is not None and entry.get("controller") != controller:
            continue
        if delayed_exile_id is not None and entry.get("id") != delayed_exile_id:
            continue

        entry_controller = str(entry.get("controller") or "")
        entry_exiled: list[str] = []
        for ref in entry.get("token_refs") or []:
            tok = _card_by_ref(sink, str(ref))
            if tok is None or not _card_on_battlefield(state, tok):
                skipped_refs.append(str(ref))
                continue
            moved = False
            move_fn = getattr(sink, "move_card", None)
            if callable(move_fn):
                try:
                    move_fn(tok.object_id, "exile", controller=tok.controller)
                    moved = True
                except TypeError:
                    try:
                        move_fn(tok.object_id, "exile")
                        moved = True
                    except Exception:
                        moved = False
            if not moved:
                players = getattr(state, "players", None)
                if isinstance(players, Mapping) and tok.controller in players:
                    bf = players[tok.controller].zones.get("battlefield")
                    if isinstance(bf, list) and tok.object_id in bf:
                        bf.remove(tok.object_id)
                    exile_zone = players[tok.controller].zones.get("exile")
                    if isinstance(exile_zone, list) and tok.object_id not in exile_zone:
                        exile_zone.append(tok.object_id)
                tok.zone = "exile"
            exiled_refs.append(str(ref))
            entry_exiled.append(str(ref))

        entry["resolved"] = True
        resolved_ids.append(str(entry.get("id") or ""))
        _emit_event(
            sink,
            MIRROR_MARCH_EXILED_EVENT,
            f"{MIRROR_MARCH_NAME} exiled {len(entry_exiled)} token(s) at end step.",
            {
                "controller": entry_controller,
                "delayed_exile_id": entry.get("id"),
                "source_ref": entry.get("source_ref"),
                "exiled_refs": entry_exiled,
            },
            actor=entry_controller or "system",
        )

    return {
        "resolved_ids": resolved_ids,
        "exiled_refs": exiled_refs,
        "skipped_refs": skipped_refs,
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_56_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_56_OPS:
        return None
    if raw_effect.get("p2_b3_56_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b3_56 effect version for {op!r}")

    actor = getattr(item, "controller", None)
    if type(actor) is not str or not actor:
        raise SemanticNodeError(f"{op} requires a valid controller")

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if type(source_ref) is not str or not source_ref:
        raise SemanticNodeError(f"{op} requires a valid source_ref")

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    bound["_stack_ref"] = getattr(item, "ref", None)

    ctx = getattr(item, "context", None)
    if op == MIRROR_MARCH_OP and isinstance(ctx, Mapping):
        for key in ("target_ref", "entering_ref", "subject_ref"):
            if key in ctx and ctx[key]:
                bound.setdefault("_target_ref", str(ctx[key]))
                break
        if "_target_ref" in bound:
            target = _card_by_ref(host, bound["_target_ref"])
            if target is not None and is_nontoken_creature_controlled_by(host, target, actor):
                chars = snapshot_creature_characteristics(host, target)
                bound["_token_characteristics"] = tuple(sorted(chars.items()))
    return bound


__all__ = [
    "KRARKS_THUMB_CAPABILITY",
    "KRARKS_THUMB_HANDLER_ID",
    "KRARKS_THUMB_NAME",
    "KRARKS_THUMB_OP",
    "KRARKS_THUMB_ORACLE_ID",
    "KRARKS_THUMB_REPLACED_EVENT",
    "KRARKS_THUMB_TEMPLATE_ID",
    "MAX_MIRROR_MARCH_FLIPS",
    "MIRROR_MARCH_CAPABILITY",
    "MIRROR_MARCH_DELAYED_EXILE_KIND",
    "MIRROR_MARCH_EXILED_EVENT",
    "MIRROR_MARCH_HANDLER_ID",
    "MIRROR_MARCH_NAME",
    "MIRROR_MARCH_OP",
    "MIRROR_MARCH_ORACLE_ID",
    "MIRROR_MARCH_RESOLVED_EVENT",
    "MIRROR_MARCH_TEMPLATE_ID",
    "P2_B3_56_INTENT_TYPES",
    "P2_B3_56_OPS",
    "P2_B3_56_ORACLE_IDS",
    "KrarksThumbFlipReplacementIntent",
    "MirrorMarchEtbTriggerIntent",
    "bind_p2_b3_56_effect",
    "count_krarks_thumbs",
    "execute_mirror_march_end_step_exile",
    "execute_p2_b3_56_intent",
    "is_nontoken_creature_controlled_by",
    "krarks_thumb_flip_count",
    "resolve_krarks_thumb_choice",
    "sample_coins_with_krarks_thumb",
    "simulate_mirror_march_flips",
    "snapshot_creature_characteristics",
]
