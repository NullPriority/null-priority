"""Astelli Reclaimer — ETB return noncreature, nonland permanent card with MV <= mana spent.

When this creature enters, return target noncreature, nonland permanent card with
mana value X or less from your graveyard to the battlefield, where X is the amount
of mana spent to cast this creature.

Works with normal casts ({3}{W}{W} -> X=5), Warp casts ({2}{W} -> X=3),
taxed casts (commander tax / Trinisphere / Sphere of Resistance), and
non-cast entries (reanimation / blink -> X=0, CR 400.7d / 107.3).
"""

from __future__ import annotations

from collections.abc import Mapping
import re

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects
from .source_references import SourceReferenceSpec


OPERATION = "etb_mana_spent_graveyard_return"
EFFECT_OP = "choose_objects"
APPLY_FIELD = "etb_mana_spent_return_version"
TEMPLATE = "etb-return-noncreature-nonland-mv-le-mana-spent-v1"
EVENT = "permanent.enter.self"
CAPABILITY = "zone.return.etb_mana_spent_graveyard_battlefield"
DEPENDENCIES = (
    CAPABILITY,
    "casting.payment.mana_unit_counts",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
)
_PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
_EXCLUDED_TYPES = ("creature", "land")
_CLAUSE = re.compile(
    r"when (?P<subject1>.+?) enters, "
    r"return target noncreature, nonland permanent card with mana value x or less "
    r"from your graveyard to the battlefield, "
    r"where x is the amount of mana spent to cast (?P<subject2>.+?)\.",
    re.IGNORECASE,
)


def target_schema() -> dict:
    return {
        "zones": ["graveyard"],
        "categories": ["card"],
        "controller_relation": "you",
        "types_none": list(_EXCLUDED_TYPES),
        "permanent_only": True,
        "count": 1,
        "mana_value_max_source": "self_entry_mana_spent_total",
    }


def instruction() -> dict:
    return {
        "op": EFFECT_OP,
        APPLY_FIELD: 1,
        "controller": "$controller",
        "destination": "battlefield",
        "max_mana_value_source": "self_entry_mana_spent_total",
        "types_none": list(_EXCLUDED_TYPES),
        "permanent_only": True,
    }


def matches_clause(text: str, *, card_name: str = "") -> bool:
    if not isinstance(text, str):
        return False
    normalized = " ".join(text.replace("’", "'").split())
    normalized = re.sub(r"^[A-Z][A-Za-z' ]{0,40} [—-] ", "", normalized)
    match = _CLAUSE.fullmatch(normalized)
    if match is None:
        return False
    s1 = match.group("subject1").strip()
    s2 = match.group("subject2").strip()
    spec = SourceReferenceSpec(card_name) if card_name else None
    for subj in (s1, s2):
        if subj.casefold() == "this creature":
            continue
        if spec is None or not spec.matches(subj):
            return False
    return True


def validate_instruction(effect: Mapping) -> None:
    if not isinstance(effect, Mapping):
        raise ValueError("ETB mana-spent return instruction must be a mapping")
    if set(effect) != {
        "op",
        APPLY_FIELD,
        "controller",
        "destination",
        "max_mana_value_source",
        "types_none",
        "permanent_only",
    }:
        raise ValueError("ETB mana-spent return instruction fields are closed")
    if thaw_value(FrozenMap(effect)) != instruction():
        raise ValueError("ETB mana-spent return instruction does not match canonical shape")


def program_dependencies(program) -> tuple[str, ...]:
    if not any(
        APPLY_FIELD in effect
        for effect in nested_effects((program.effects, program.handlers))
    ):
        return ()
    if (
        (program.event, program.active_zone) != (EVENT, "battlefield")
        or bool(program.event_condition)
        or program.cost_schema is not None
        or program.handlers
        or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or len(program.effects) != 1
        or FrozenMap(program.target_schema or {}) != FrozenMap(target_schema())
    ):
        raise ValueError("ETB mana-spent return requires its exact self-entry targeted trigger")
    validate_instruction(program.effects[0])
    return DEPENDENCIES


def is_legal_card_type(host, card) -> bool:
    """True iff ``card`` is a noncreature, nonland permanent card (CR 110.4)."""
    if not getattr(card, "is_card_object", False):
        return False
    data = host._effective_card_data(card)
    types = set(host._type_parts(data["type_line"])[0])
    if not types.intersection(_PERMANENT_TYPES):
        return False
    if types.intersection(_EXCLUDED_TYPES):
        return False
    return True


def card_mana_value(host, card) -> int:
    data = host._effective_card_data(card)
    raw = data.get("mana_value")
    if type(raw) is bool or not isinstance(raw, (int, float)) or raw < 0:
        raise ValueError("Graveyard return candidate mana value is unavailable or malformed")
    return int(raw)


def resolve_entry_mana_spent_total(host, item) -> int:
    """Return the exact integer amount of mana spent to cast the entering permanent.

    Reads immutable ``source_entry_cast_information`` payment provenance first,
    then ``mana_spent_total`` on the trigger context. Non-cast entries (reanimate,
    blink, token) return ``0``. Negative/bool/malformed values fail closed.
    """
    from ..source_entry_cast_information import (
        SOURCE_ENTRY_CAST_INFORMATION_FIELD,
        EntryCastInformation,
    )
    from ..spell_mana_counts import SpellManaSpentCounts

    ctx = item.context
    if SOURCE_ENTRY_CAST_INFORMATION_FIELD in ctx:
        raw_info = ctx[SOURCE_ENTRY_CAST_INFORMATION_FIELD]
        if raw_info is None:
            return 0
        info = raw_info if isinstance(raw_info, EntryCastInformation) else EntryCastInformation.from_dict(raw_info)
        payment = getattr(info, "payment", None)
        if payment is not None:
            if not isinstance(payment, SpellManaSpentCounts):
                raise ValueError("Entry cast payment provenance is malformed")
            return sum(payment.amounts)
    if "mana_spent_total" in ctx:
        raw_total = ctx["mana_spent_total"]
        if raw_total is None:
            return 0
        if type(raw_total) is not int or raw_total < 0:
            raise ValueError("Entry mana_spent_total provenance is malformed")
        return raw_total
    return 0


def legal_graveyard_targets(host, controller: str, max_mana_value: int) -> tuple:
    """Return controller's graveyard card objects eligible for return with MV <= X."""
    if type(controller) is not str or controller not in host.state.players:
        raise ValueError("Graveyard return controller is unknown")
    if type(max_mana_value) is not int or max_mana_value < 0:
        raise ValueError("Graveyard return max_mana_value must be a nonnegative integer")
    eligible = []
    for object_id in host.state.players[controller].zones["graveyard"]:
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "graveyard" or card.owner != controller:
            continue
        if not is_legal_card_type(host, card):
            continue
        data = host._effective_card_data(card)
        mv = data.get("mana_value")
        if type(mv) is bool or not isinstance(mv, (int, float)) or mv < 0:
            continue
        if mv <= max_mana_value:
            eligible.append(card)
    return tuple(eligible)


def _validate_resolving_trigger(host, effect: Mapping, *, actor: str):
    from ..continuous_effect_state import ResolutionEffectSource

    source_meta = ResolutionEffectSource.from_effect(effect)
    item = next((entry for entry in host.state.stack if entry.ref == source_meta.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    if (
        item is None
        or item.kind not in {"triggered_ability", "triggered_ability_copy"}
        or item.controller != actor
        or actor not in host.active_seats
        or item.context.get("currently_resolving") is not True
        or item.context.get("event") != EVENT
        or program is None
        or not host.semantic_program_is_current_trusted(program)
        or not program_dependencies(program)
        or not set(DEPENDENCIES).issubset(program.capability_dependencies)
    ):
        raise ValueError("ETB mana-spent return lost its trusted resolving trigger")
    return item


def apply_etb_mana_spent_return(
    host,
    effect: Mapping,
    *,
    actor: str,
    operation: str = OPERATION,
    reason: str = "Astelli Reclaimer return",
) -> str | None:
    """Revalidate target legality (CR 608.2b) and return the card to battlefield.

    Returns the returned card's ref if moved, or ``None`` if no legal target
    remained (fizzle / target left graveyard / mana value exceeded X).
    """
    from ..zone_transitions import ZoneTransitionOwner

    del operation
    clean = {k: v for k, v in effect.items() if k not in ("_runtime_source", "reason", "_replacement_selections")}
    if set(clean) != {"op", APPLY_FIELD, "card"} or clean.get("op") != EFFECT_OP:
        raise GameRuleError("ETB mana-spent return payload is malformed")
    if type(clean.get(APPLY_FIELD)) is not int or clean[APPLY_FIELD] != 1:
        raise GameRuleError("ETB mana-spent return version must be integer 1")
    target_ref = clean.get("card")
    if target_ref is not None and (type(target_ref) is not str or not target_ref):
        raise GameRuleError("ETB mana-spent return target ref is malformed")

    try:
        item = _validate_resolving_trigger(host, effect, actor=actor)
        max_mv = resolve_entry_mana_spent_total(host, item)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    if target_ref is None:
        return None
    card = next((c for c in host.state.cards.values() if c.ref == target_ref), None)
    if (
        card is None
        or card.zone != "graveyard"
        or card.owner != actor
        or not is_legal_card_type(host, card)
    ):
        return None
    mv = host._effective_card_data(card).get("mana_value")
    if type(mv) is bool or not isinstance(mv, (int, float)) or mv < 0 or mv > max_mv:
        return None

    prior_logical_id = card.logical_object_id
    ZoneTransitionOwner(host).move_card(
        card.object_id,
        "battlefield",
        controller=actor,
        reason=reason or item.label,
        semantic_events=True,
        replacement_selections=effect.get("_replacement_selections", ()),
    )
    after = host.state.cards.get(card.object_id)
    if after is not None and after.zone == "battlefield" and after.logical_object_id != prior_logical_id:
        return after.ref
    return None
