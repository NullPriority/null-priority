"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-100`` (``p2-b3-40``).

Cards covered:
1. Grell Philosopher (``d5dc00cb-1510-4ce9-8dd9-0722f65d34b4``, CLB)
   - ``Aberrant Tinkering — When this creature enters and at the beginning of
     your upkeep, each Horror you control gains all activated abilities of
     target artifact an opponent controls until end of turn. You may spend blue
     mana as though it were mana of any color to activate those abilities.``
   - Revalidates target artifact on resolution (CR 608.2b): fizzles if the
     target left the battlefield, phased out, stopped being an artifact, or is
     no longer controlled by an opponent.
   - Snapshots the target artifact's activated abilities and the set of Horrors
     controlled by the trigger controller at resolution time (CR 611.2c).
   - Records until-end-of-turn ability grants with ``mana_spend_rule`` set to
     ``"blue_as_any_color"`` in both ``state.annotations`` and each affected
     Horror's ``annotations``.

2. Haunted One (``689cd6a8-8be0-49a6-9758-a81cc9f55cc8``, CLB)
   - ``Commander creatures you own have "Whenever this creature becomes tapped,
     it and other creatures you control that share a creature type with it each
     get +2/+0 and gain undying until end of turn."`` (reminder text stripped)
   - While Haunted One is on the battlefield and unphased, commander creatures
     its controller owns gain the tap-triggered ability.
   - On resolution, locks in the tapped commander (if still on the battlefield
     under the controller's control) and all other creatures the controller
     controls that share a creature type with it (CR 611.2c).
   - Applies Layer 7c ``+2/+0`` and Layer 6 ``add_ability("Undying")`` via
     ``create_resolution_continuous_effect_components`` with duration
     ``ContinuousEffectDuration.UNTIL_END_OF_TURN``.
   - Undying (CR 702.93a): when a creature with undying dies with zero
     ``+1/+1`` counters on it, returns it from its owner's graveyard to the
     battlefield under its owner's control with one ``+1/+1`` counter.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

GRELL_PHILOSOPHER_ORACLE_ID = "d5dc00cb-1510-4ce9-8dd9-0722f65d34b4"
GRELL_PHILOSOPHER_NAME = "Grell Philosopher"
GRELL_PHILOSOPHER_CAPABILITY = "trigger.grell_philosopher.horrors_gain_artifact_abilities"
GRELL_PHILOSOPHER_TEMPLATE_ID = "p2-b3-40-grell-philosopher-aberrant-tinkering-v1"
GRELL_PHILOSOPHER_OP = "p2_b3_40_grell_philosopher_trigger"
GRELL_PHILOSOPHER_HANDLER_ID = "choice.p2_b3_40.grell_philosopher.v1"
GRELL_PHILOSOPHER_EVENT = "p2.b3_40.grell_philosopher.abilities_granted"
GRELL_PHILOSOPHER_FIZZLE_EVENT = "p2.b3_40.grell_philosopher.fizzled"
GRELL_PHILOSOPHER_ANNOTATION_KIND = "p2_b3_40.grell_philosopher.ability_grant"
GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY = "p2_b3_40_granted_activated_abilities"
GRELL_PHILOSOPHER_MANA_SPEND_RULE = "blue_as_any_color"

HAUNTED_ONE_ORACLE_ID = "689cd6a8-8be0-49a6-9758-a81cc9f55cc8"
HAUNTED_ONE_NAME = "Haunted One"
HAUNTED_ONE_CAPABILITY = "static.haunted_one.commander_tap_buff_undying"
HAUNTED_ONE_TEMPLATE_ID = "p2-b3-40-haunted-one-background-v1"
HAUNTED_ONE_STATIC_OP = "p2_b3_40_haunted_one_static"
HAUNTED_ONE_TAP_OP = "p2_b3_40_haunted_one_tap_trigger"
HAUNTED_ONE_UNDYING_OP = "p2_b3_40_haunted_one_undying"
HAUNTED_ONE_HANDLER_ID = "choice.p2_b3_40.haunted_one_tap.v1"
HAUNTED_ONE_UNDYING_HANDLER_ID = "choice.p2_b3_40.haunted_one_undying.v1"
HAUNTED_ONE_TAP_EVENT = "p2.b3_40.haunted_one.tap_buff_granted"
HAUNTED_ONE_UNDYING_EVENT = "p2.b3_40.haunted_one.undying_returned"
HAUNTED_ONE_UNDYING_SKIPPED_EVENT = "p2.b3_40.haunted_one.undying_skipped"
HAUNTED_ONE_ANNOTATION_KIND = "p2_b3_40.haunted_one.tap_buff"
HAUNTED_ONE_CARD_ANNOTATION_KEY = "p2_b3_40_haunted_one_buff"
HAUNTED_ONE_POWER_BONUS = 2
HAUNTED_ONE_TOUGHNESS_BONUS = 0

P2_B3_40_ORACLE_IDS: dict[str, str] = {
    GRELL_PHILOSOPHER_NAME: GRELL_PHILOSOPHER_ORACLE_ID,
    HAUNTED_ONE_NAME: HAUNTED_ONE_ORACLE_ID,
}

P2_B3_40_OPS: frozenset[str] = frozenset(
    {
        GRELL_PHILOSOPHER_OP,
        HAUNTED_ONE_STATIC_OP,
        HAUNTED_ONE_TAP_OP,
        HAUNTED_ONE_UNDYING_OP,
    }
)

_REMINDER_RE = re.compile(r"\s*\([^)]*\)")
_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")
_COLOR_SYMBOLS = frozenset({"W", "U", "B", "R", "G"})
_NON_CREATURE_SUBTYPES = frozenset(
    {
        "artifact",
        "aura",
        "background",
        "battle",
        "blood",
        "clue",
        "contraption",
        "curse",
        "desert",
        "equipment",
        "food",
        "forest",
        "fortification",
        "gate",
        "island",
        "lair",
        "locus",
        "mine",
        "mountain",
        "plains",
        "power-plant",
        "powerstone",
        "saga",
        "shrine",
        "siege",
        "sphere",
        "swamp",
        "tower",
        "treasure",
        "urza's",
        "vehicle",
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _strip_reminder_text(text: str) -> str:
    return _REMINDER_RE.sub("", text).strip()


def _effective_types(state_or_host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    if hasattr(state_or_host, "_effective_type_parts"):
        try:
            return state_or_host._effective_type_parts(card)
        except Exception:
            pass
    type_line = getattr(card, "type_line", None)
    if not type_line:
        ann = getattr(card, "annotations", None) or {}
        overrides = ann.get("copy_overrides") or {}
        type_line = overrides.get("type_line") or ann.get("type_line") or ""
    return type_parts(str(type_line))


def is_creature_card(card: Any, host: Any = None) -> bool:
    if card is None:
        return False
    types, _, _ = _effective_types(host, card)
    return "creature" in types


def is_artifact_card(card: Any, host: Any = None) -> bool:
    if card is None:
        return False
    types, _, _ = _effective_types(host, card)
    return "artifact" in types


def has_all_creature_types(card: Any) -> bool:
    text = str(getattr(card, "oracle_text", "") or "").casefold()
    if "changeling" in text or "every creature type" in text:
        return True
    kw = getattr(card, "keywords", ()) or ()
    return any(str(k).casefold() == "changeling" for k in kw)


def creature_subtypes(card: Any, host: Any = None) -> frozenset[str]:
    if not is_creature_card(card, host):
        return frozenset()
    _, subtypes, _ = _effective_types(host, card)
    return frozenset(
        s.casefold() for s in subtypes if s.casefold() not in _NON_CREATURE_SUBTYPES
    )


def is_horror_card(card: Any, host: Any = None) -> bool:
    if not is_creature_card(card, host):
        return False
    if has_all_creature_types(card):
        return True
    return "horror" in creature_subtypes(card, host)


def shares_creature_type(card_a: Any, card_b: Any, host: Any = None) -> bool:
    if not is_creature_card(card_a, host) or not is_creature_card(card_b, host):
        return False
    if has_all_creature_types(card_a) or has_all_creature_types(card_b):
        return True
    subs_a = creature_subtypes(card_a, host)
    subs_b = creature_subtypes(card_b, host)
    return bool(subs_a & subs_b)


def is_commander_card(card: Any, state: Any = None) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "is_commander", False)):
        return True
    annotations = getattr(card, "annotations", None) or {}
    if annotations.get("is_commander"):
        return True
    if state is not None:
        owner = getattr(card, "owner", None)
        player = state.players.get(owner) if hasattr(state, "players") else None
        if player is not None:
            cmd_ids = getattr(player, "commander_ids", None) or ()
            if getattr(card, "object_id", None) in cmd_ids or getattr(card, "ref", None) in cmd_ids:
                return True
            cmd_zone = player.zones.get("command")
            if cmd_zone is not None and getattr(card, "object_id", None) in cmd_zone:
                return True
    return False


def _card_by_ref(host_or_state: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    state = getattr(host_or_state, "state", host_or_state)
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def _card_by_object_id(host_or_state: Any, object_id: str | None) -> Any | None:
    if not object_id:
        return None
    state = getattr(host_or_state, "state", host_or_state)
    return state.cards.get(object_id)


def _is_active_opponent(state: Any, actor: str, candidate_player: str | None) -> bool:
    if not candidate_player or candidate_player == actor:
        return False
    player = state.players.get(candidate_player)
    return bool(player is not None and getattr(player, "in_game", False))


def legal_opponent_artifacts(host_or_state: Any, actor: str) -> tuple[Any, ...]:
    state = getattr(host_or_state, "state", host_or_state)
    found = [
        card
        for card in state.cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and not getattr(card, "phased_out", False)
        and is_artifact_card(card, host_or_state)
        and _is_active_opponent(state, actor, getattr(card, "controller", None))
    ]
    found.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(found)


def horror_cards_controlled(host_or_state: Any, actor: str) -> tuple[Any, ...]:
    state = getattr(host_or_state, "state", host_or_state)
    found = [
        card
        for card in state.cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and not getattr(card, "phased_out", False)
        and getattr(card, "controller", None) == actor
        and is_horror_card(card, host_or_state)
    ]
    found.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(found)


def extract_activated_abilities(card: Any, host: Any = None) -> tuple[dict[str, str], ...]:
    """Extract activated abilities (``cost: effect``) from a card's oracle text.

    Strips reminder text ``(...)`` and preserves both mana and non-mana
    activated abilities.
    """
    raw_text = getattr(card, "oracle_text", None)
    if not raw_text:
        ann = getattr(card, "annotations", None) or {}
        overrides = ann.get("copy_overrides") or {}
        raw_text = overrides.get("oracle_text") or ann.get("oracle_text") or ""
    if not raw_text and host is not None and hasattr(host, "db"):
        rec = getattr(host.db, "by_oracle_id", {}).get(getattr(card, "oracle_id", None))
        if rec is not None:
            raw_text = getattr(rec, "oracle_text", "") or ""
    raw_text = str(raw_text or "")
    if not raw_text:
        return ()
    abilities: list[dict[str, str]] = []
    for raw_line in raw_text.splitlines():
        line = _strip_reminder_text(raw_line)
        if not line:
            continue
        # Handle equip/keyword-like colon-separated activated abilities directly
        if ":" not in line:
            continue
        cost, effect = line.split(":", 1)
        cost = cost.strip()
        effect = effect.strip()
        if not cost or not effect:
            continue
        abilities.append({"cost": cost, "effect": effect, "text": f"{cost}: {effect}"})
    return tuple(abilities)


def can_spend_blue_as_any_color_for_grant(grant: Mapping[str, Any]) -> bool:
    return grant.get("mana_spend_rule") == GRELL_PHILOSOPHER_MANA_SPEND_RULE


def spend_blue_as_any_color(
    mana_pool: Mapping[str, int],
    cost: str,
) -> dict[str, int] | None:
    """Pay a mana ``cost`` allowing blue (``U``) to be spent as any color.

    Returns the remaining mana pool if payable, or ``None`` if insufficient.
    """
    pool = {str(k).upper(): int(v) for k, v in mana_pool.items()}
    symbols = [m.upper() for m in _MANA_SYMBOL_RE.findall(cost)]
    generic = 0
    colored_needed: list[str] = []
    for sym in symbols:
        if sym in {"T", "Q"}:
            continue
        if sym.isdigit():
            generic += int(sym)
        elif sym in _COLOR_SYMBOLS:
            colored_needed.append(sym)
        elif sym == "C":
            if pool.get("C", 0) <= 0:
                return None
            pool["C"] -= 1

    # Pay matching colored mana first
    unpaid_colors: list[str] = []
    for color in colored_needed:
        if pool.get(color, 0) > 0:
            pool[color] -= 1
        else:
            unpaid_colors.append(color)

    # Spend blue mana as though it were mana of any color for remaining colored pips
    for _ in unpaid_colors:
        if pool.get("U", 0) > 0:
            pool["U"] -= 1
        else:
            return None

    # Pay generic cost using non-U colors first, then C, then U
    for _ in range(generic):
        for key in ("C", "W", "B", "R", "G", "U"):
            if pool.get(key, 0) > 0:
                pool[key] -= 1
                break
        else:
            return None

    return pool


def haunted_one_active_for_owner(host_or_state: Any, owner: str) -> bool:
    state = getattr(host_or_state, "state", host_or_state)
    for card in state.cards.values():
        if (
            getattr(card, "zone", None) == "battlefield"
            and not getattr(card, "phased_out", False)
            and getattr(card, "controller", None) == owner
            and getattr(card, "printed_name", None) == HAUNTED_ONE_NAME
        ):
            return True
    return False


def haunted_one_affected_creatures(
    host_or_state: Any,
    controller: str,
    commander_card: Any,
) -> tuple[Any, ...]:
    """Return the tapped commander (if still on battlefield under ``controller``)
    and all other creatures ``controller`` controls that share a creature type
    with it (CR 611.2c).
    """
    state = getattr(host_or_state, "state", host_or_state)
    if commander_card is None:
        return ()
    affected: list[Any] = []
    cmd_oid = getattr(commander_card, "object_id", None)
    for card in state.cards.values():
        if (
            getattr(card, "zone", None) != "battlefield"
            or getattr(card, "phased_out", False)
            or getattr(card, "controller", None) != controller
            or not is_creature_card(card, host_or_state)
        ):
            continue
        if getattr(card, "object_id", None) == cmd_oid:
            affected.append(card)
        elif shares_creature_type(card, commander_card, host_or_state):
            affected.append(card)
    affected.sort(key=lambda c: str(getattr(c, "ref", "")))
    return tuple(affected)


def cleanup_p2_b3_40_end_of_turn(state: Any) -> int:
    """Remove expired end-of-turn ``p2_b3_40`` annotation records from state and cards.

    Returns the number of annotation records removed.
    """
    removed = 0
    kept_state_annotations: list[dict[str, Any]] = []
    for entry in state.annotations:
        if isinstance(entry, Mapping) and entry.get("kind") in {
            GRELL_PHILOSOPHER_ANNOTATION_KIND,
            HAUNTED_ONE_ANNOTATION_KIND,
        } and entry.get("expires") == "end_of_turn":
            removed += 1
        else:
            kept_state_annotations.append(entry)
    state.annotations[:] = kept_state_annotations

    for card in state.cards.values():
        ann = getattr(card, "annotations", None)
        if not isinstance(ann, dict):
            continue
        for key in (GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY, HAUNTED_ONE_CARD_ANNOTATION_KEY):
            if key in ann:
                val = ann[key]
                if isinstance(val, list):
                    kept = [
                        row
                        for row in val
                        if not (isinstance(row, Mapping) and row.get("expires") == "end_of_turn")
                    ]
                    removed += len(val) - len(kept)
                    if kept:
                        ann[key] = kept
                    else:
                        del ann[key]
                else:
                    removed += 1
                    del ann[key]
    return removed


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GrellPhilosopherGrantIntent:
    actor: str
    target_artifact_ref: str | None
    target_artifact_logical_id: str | None = None
    source_object_id: str | None = None
    stack_ref: str | None = None

    def validate(self) -> None:
        if not self.actor:
            raise SemanticNodeError("GrellPhilosopherGrantIntent requires an actor")


@dataclass(frozen=True, slots=True)
class HauntedOneTapBuffIntent:
    actor: str
    commander_object_id: str
    commander_logical_id: str | None = None
    source_object_id: str | None = None
    source_logical_object_id: str | None = None
    stack_ref: str | None = None

    def validate(self) -> None:
        if not self.actor or not self.commander_object_id:
            raise SemanticNodeError("HauntedOneTapBuffIntent requires actor and commander_object_id")


@dataclass(frozen=True, slots=True)
class HauntedOneUndyingReturnIntent:
    actor: str
    card_object_id: str
    card_logical_id: str | None = None
    plus_one_counters_at_death: int = 0
    stack_ref: str | None = None

    def validate(self) -> None:
        if not self.actor or not self.card_object_id:
            raise SemanticNodeError("HauntedOneUndyingReturnIntent requires actor and card_object_id")
        if self.plus_one_counters_at_death < 0:
            raise SemanticNodeError("plus_one_counters_at_death must be non-negative")


P2_B3_40_INTENT_TYPES: tuple[type[Any], ...] = (
    GrellPhilosopherGrantIntent,
    HauntedOneTapBuffIntent,
    HauntedOneUndyingReturnIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_grell_philosopher_grant(
    sink: Any,
    intent: GrellPhilosopherGrantIntent,
) -> dict[str, Any]:
    state = sink.state
    target = _card_by_ref(sink, intent.target_artifact_ref)
    if (
        target is None
        or (
            intent.target_artifact_logical_id is not None
            and getattr(target, "logical_object_id", None) != intent.target_artifact_logical_id
        )
        or getattr(target, "zone", None) != "battlefield"
        or getattr(target, "phased_out", False)
        or not is_artifact_card(target, sink)
        or not _is_active_opponent(state, intent.actor, getattr(target, "controller", None))
    ):
        sink._log(
            intent.actor,
            GRELL_PHILOSOPHER_FIZZLE_EVENT,
            f"{GRELL_PHILOSOPHER_NAME} trigger fizzled because the target artifact is no longer legal.",
            {
                "target_artifact_ref": intent.target_artifact_ref,
                "source_object_id": intent.source_object_id,
            },
        )
        return {
            "fizzled": True,
            "target_artifact_ref": intent.target_artifact_ref,
            "affected_object_ids": (),
            "granted_abilities": (),
        }

    abilities = extract_activated_abilities(target, sink)
    horrors = horror_cards_controlled(sink, intent.actor)
    affected_ids = tuple(str(h.object_id) for h in horrors)
    affected_refs = tuple(str(h.ref) for h in horrors)

    grant_record: dict[str, Any] = {
        "kind": GRELL_PHILOSOPHER_ANNOTATION_KIND,
        "controller": intent.actor,
        "source_object_id": intent.source_object_id,
        "source_artifact_ref": str(target.ref),
        "source_artifact_object_id": str(target.object_id),
        "source_artifact_name": str(getattr(target, "printed_name", "")),
        "affected_object_ids": list(affected_ids),
        "affected_refs": list(affected_refs),
        "granted_abilities": [dict(a) for a in abilities],
        "mana_spend_rule": GRELL_PHILOSOPHER_MANA_SPEND_RULE,
        "expires": "end_of_turn",
        "turn_sequence": getattr(state, "turn_sequence", 0),
    }
    state.annotations.append(grant_record)

    for horror in horrors:
        ann = horror.annotations
        existing = ann.setdefault(GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY, [])
        existing.append(
            {
                "source_artifact_ref": str(target.ref),
                "source_artifact_object_id": str(target.object_id),
                "granted_abilities": [dict(a) for a in abilities],
                "mana_spend_rule": GRELL_PHILOSOPHER_MANA_SPEND_RULE,
                "expires": "end_of_turn",
            }
        )

    sink._log(
        intent.actor,
        GRELL_PHILOSOPHER_EVENT,
        (
            f"{GRELL_PHILOSOPHER_NAME} granted {len(abilities)} activated "
            f"ability(ies) from {target.printed_name} to {len(horrors)} Horror(s) "
            "until end of turn (blue mana may be spent as any color)."
        ),
        {
            "target_artifact_ref": str(target.ref),
            "target_artifact_object_id": str(target.object_id),
            "affected_object_ids": list(affected_ids),
            "affected_refs": list(affected_refs),
            "granted_abilities": [dict(a) for a in abilities],
            "mana_spend_rule": GRELL_PHILOSOPHER_MANA_SPEND_RULE,
        },
    )
    return {
        "fizzled": False,
        "target_artifact_ref": str(target.ref),
        "affected_object_ids": affected_ids,
        "granted_abilities": abilities,
        "mana_spend_rule": GRELL_PHILOSOPHER_MANA_SPEND_RULE,
    }


def _execute_haunted_one_tap_buff(
    sink: Any,
    intent: HauntedOneTapBuffIntent,
) -> dict[str, Any]:
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent,
        ResolutionEffectSource,
        create_resolution_continuous_effect_components,
    )

    state = sink.state
    commander = _card_by_object_id(sink, intent.commander_object_id)
    if commander is None:
        return {"affected_object_ids": (), "power_bonus": 0, "toughness_bonus": 0}

    affected = haunted_one_affected_creatures(sink, intent.actor, commander)
    affected_ids = tuple(str(c.object_id) for c in affected)
    affected_refs = tuple(str(c.ref) for c in affected)

    if affected:
        source = ResolutionEffectSource(
            stack_ref=intent.stack_ref or f"haunted-one:{intent.commander_object_id}",
            object_id=intent.source_object_id,
            logical_object_id=intent.source_logical_object_id,
        )
        components = (
            ResolutionContinuousComponent(
                Layer.ABILITY,
                "6",
                (ContinuousOperation("add_ability", "Undying"),),
            ),
            ResolutionContinuousComponent(
                Layer.POWER_TOUGHNESS,
                "7c",
                (
                    ContinuousOperation(
                        "modify_power_toughness",
                        (HAUNTED_ONE_POWER_BONUS, HAUNTED_ONE_TOUGHNESS_BONUS),
                    ),
                ),
            ),
        )
        create_resolution_continuous_effect_components(
            sink,
            source=source,
            targets=affected,
            components=components,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )

    record: dict[str, Any] = {
        "kind": HAUNTED_ONE_ANNOTATION_KIND,
        "controller": intent.actor,
        "commander_object_id": intent.commander_object_id,
        "affected_object_ids": list(affected_ids),
        "affected_refs": list(affected_refs),
        "power_bonus": HAUNTED_ONE_POWER_BONUS,
        "toughness_bonus": HAUNTED_ONE_TOUGHNESS_BONUS,
        "granted_keyword": "undying",
        "expires": "end_of_turn",
        "turn_sequence": getattr(state, "turn_sequence", 0),
    }
    state.annotations.append(record)

    for creature in affected:
        ann = creature.annotations
        existing = ann.setdefault(HAUNTED_ONE_CARD_ANNOTATION_KEY, [])
        existing.append(
            {
                "commander_object_id": intent.commander_object_id,
                "power_bonus": HAUNTED_ONE_POWER_BONUS,
                "toughness_bonus": HAUNTED_ONE_TOUGHNESS_BONUS,
                "granted_keyword": "undying",
                "expires": "end_of_turn",
            }
        )

    sink._log(
        intent.actor,
        HAUNTED_ONE_TAP_EVENT,
        (
            f"{HAUNTED_ONE_NAME} gave {len(affected)} creature(s) +2/+0 and "
            "undying until end of turn."
        ),
        {
            "commander_object_id": intent.commander_object_id,
            "affected_object_ids": list(affected_ids),
            "affected_refs": list(affected_refs),
            "power_bonus": HAUNTED_ONE_POWER_BONUS,
            "toughness_bonus": HAUNTED_ONE_TOUGHNESS_BONUS,
            "granted_keyword": "undying",
        },
    )
    return {
        "affected_object_ids": affected_ids,
        "affected_refs": affected_refs,
        "power_bonus": HAUNTED_ONE_POWER_BONUS,
        "toughness_bonus": HAUNTED_ONE_TOUGHNESS_BONUS,
    }


def _execute_haunted_one_undying_return(
    sink: Any,
    intent: HauntedOneUndyingReturnIntent,
) -> dict[str, Any]:
    # CR 702.93a intervening-if: had no +1/+1 counters on it when it died
    if intent.plus_one_counters_at_death > 0:
        sink._log(
            intent.actor,
            HAUNTED_ONE_UNDYING_SKIPPED_EVENT,
            "Undying did not return the creature because it had a +1/+1 counter when it died.",
            {
                "card_object_id": intent.card_object_id,
                "plus_one_counters_at_death": intent.plus_one_counters_at_death,
            },
        )
        return {"returned": False, "reason": "had_plus_one_counter"}

    card = _card_by_object_id(sink, intent.card_object_id)
    if (
        card is None
        or (
            intent.card_logical_id is not None
            and getattr(card, "logical_object_id", None) != intent.card_logical_id
        )
        or getattr(card, "zone", None) != "graveyard"
    ):
        return {"returned": False, "reason": "not_in_graveyard"}

    owner = str(getattr(card, "owner", intent.actor))
    returned = sink.move_card(
        card.object_id,
        "battlefield",
        controller=owner,
    )
    target_card = returned if returned is not None else card
    target_card.counters["+1/+1"] = target_card.counters.get("+1/+1", 0) + 1

    sink._log(
        owner,
        HAUNTED_ONE_UNDYING_EVENT,
        (
            f"Undying returned {target_card.printed_name} to the battlefield "
            f"under {owner}'s control with a +1/+1 counter."
        ),
        {
            "card_object_id": str(target_card.object_id),
            "card_ref": str(target_card.ref),
            "owner": owner,
            "plus_one_counters": target_card.counters.get("+1/+1", 0),
        },
    )
    return {
        "returned": True,
        "card_object_id": str(target_card.object_id),
        "card_ref": str(target_card.ref),
        "owner": owner,
        "plus_one_counters": target_card.counters.get("+1/+1", 0),
    }


def execute_p2_b3_40_intent(sink: Any, intent: Any) -> dict[str, Any]:
    intent.validate()
    if isinstance(intent, GrellPhilosopherGrantIntent):
        return _execute_grell_philosopher_grant(sink, intent)
    if isinstance(intent, HauntedOneTapBuffIntent):
        return _execute_haunted_one_tap_buff(sink, intent)
    if isinstance(intent, HauntedOneUndyingReturnIntent):
        return _execute_haunted_one_undying_return(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_40 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_40_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == GRELL_PHILOSOPHER_OP:
        if raw_effect.get("p2_b3_40_version") != 1:
            raise ValueError("Grell Philosopher effect requires p2_b3_40_version == 1")
        targets = list(getattr(item, "targets", ()) or ())
        ctx = getattr(item, "context", None) or {}
        target_ref = str(
            raw_effect.get("_target_artifact_ref")
            or ctx.get("target_artifact_ref")
            or (targets[0] if targets else "")
        )
        target_card = _card_by_ref(host, target_ref) if target_ref else None
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_target_artifact_ref": target_ref or None,
            "_target_artifact_logical_id": (
                target_card.logical_object_id if target_card is not None else None
            ),
            "_source_object_id": getattr(item, "source_object_id", None),
        }

    if op == HAUNTED_ONE_STATIC_OP:
        if raw_effect.get("p2_b3_40_version") != 1:
            raise ValueError("Haunted One static effect requires p2_b3_40_version == 1")
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_source_object_id": getattr(item, "source_object_id", None),
        }

    if op == HAUNTED_ONE_TAP_OP:
        if raw_effect.get("p2_b3_40_version") != 1:
            raise ValueError("Haunted One tap effect requires p2_b3_40_version == 1")
        ctx = getattr(item, "context", None) or {}
        commander_oid = str(
            raw_effect.get("_commander_object_id")
            or ctx.get("commander_object_id")
            or getattr(item, "source_object_id", "")
        )
        commander_card = _card_by_object_id(host, commander_oid) if commander_oid else None
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_commander_object_id": commander_oid,
            "_commander_logical_id": (
                commander_card.logical_object_id if commander_card is not None else None
            ),
            "_source_object_id": getattr(item, "source_object_id", None),
            "_source_logical_object_id": ctx.get("source_logical_object_id"),
        }

    if op == HAUNTED_ONE_UNDYING_OP:
        if raw_effect.get("p2_b3_40_version") != 1:
            raise ValueError("Haunted One undying effect requires p2_b3_40_version == 1")
        ctx = getattr(item, "context", None) or {}
        card_oid = str(
            raw_effect.get("_card_object_id")
            or ctx.get("card_object_id")
            or getattr(item, "source_object_id", "")
        )
        card = _card_by_object_id(host, card_oid) if card_oid else None
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_card_object_id": card_oid,
            "_card_logical_id": (
                card.logical_object_id if card is not None else None
            ),
            "_plus_one_counters_at_death": int(
                raw_effect.get(
                    "_plus_one_counters_at_death",
                    ctx.get("plus_one_counters_at_death", 0),
                )
            ),
        }

    return None


__all__ = [
    "GRELL_PHILOSOPHER_ANNOTATION_KIND",
    "GRELL_PHILOSOPHER_CAPABILITY",
    "GRELL_PHILOSOPHER_CARD_ANNOTATION_KEY",
    "GRELL_PHILOSOPHER_EVENT",
    "GRELL_PHILOSOPHER_FIZZLE_EVENT",
    "GRELL_PHILOSOPHER_HANDLER_ID",
    "GRELL_PHILOSOPHER_MANA_SPEND_RULE",
    "GRELL_PHILOSOPHER_NAME",
    "GRELL_PHILOSOPHER_OP",
    "GRELL_PHILOSOPHER_ORACLE_ID",
    "GRELL_PHILOSOPHER_TEMPLATE_ID",
    "GrellPhilosopherGrantIntent",
    "HAUNTED_ONE_ANNOTATION_KIND",
    "HAUNTED_ONE_CAPABILITY",
    "HAUNTED_ONE_CARD_ANNOTATION_KEY",
    "HAUNTED_ONE_HANDLER_ID",
    "HAUNTED_ONE_NAME",
    "HAUNTED_ONE_ORACLE_ID",
    "HAUNTED_ONE_POWER_BONUS",
    "HAUNTED_ONE_STATIC_OP",
    "HAUNTED_ONE_TAP_EVENT",
    "HAUNTED_ONE_TAP_OP",
    "HAUNTED_ONE_TEMPLATE_ID",
    "HAUNTED_ONE_TOUGHNESS_BONUS",
    "HAUNTED_ONE_UNDYING_EVENT",
    "HAUNTED_ONE_UNDYING_HANDLER_ID",
    "HAUNTED_ONE_UNDYING_OP",
    "HAUNTED_ONE_UNDYING_SKIPPED_EVENT",
    "HauntedOneTapBuffIntent",
    "HauntedOneUndyingReturnIntent",
    "P2_B3_40_INTENT_TYPES",
    "P2_B3_40_OPS",
    "P2_B3_40_ORACLE_IDS",
    "bind_p2_b3_40_effect",
    "can_spend_blue_as_any_color_for_grant",
    "cleanup_p2_b3_40_end_of_turn",
    "creature_subtypes",
    "execute_p2_b3_40_intent",
    "extract_activated_abilities",
    "has_all_creature_types",
    "haunted_one_active_for_owner",
    "haunted_one_affected_creatures",
    "horror_cards_controlled",
    "is_artifact_card",
    "is_commander_card",
    "is_creature_card",
    "is_horror_card",
    "legal_opponent_artifacts",
    "shares_creature_type",
    "spend_blue_as_any_color",
]
