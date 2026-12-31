"""Neutral rule owner for kicker-sacrifice-land damage prevention spells.

Covers two closed CR 702.32 / CR 615 / CR 115 / CR 601.2d / CR 608.2b spell
shapes reusing only existing trusted capabilities (zero new capabilities):

1. ``combat_source_all``:
   "Kicker—Sacrifice a land.
    Prevent all combat damage target creature would deal this turn. If this
    spell was kicked, prevent all combat damage another target creature would
    deal this turn."
   - Unkicked: 1 target creature; creates one combat-only source prevention
     shield via ``_apply_create_damage_prevention_shield``.
   - Kicked: requires sacrificing one controlled phased-in land and choosing
     2 distinct target creatures; creates two combat-only source prevention
     shields.

2. ``divided_amount``:
   "Kicker—Sacrifice a land.
    Prevent the next N damage that would be dealt this turn to any number of
    targets, divided as you choose. If this spell was kicked, prevent the next
    M damage this way instead."
   - Unkicked total = N (e.g. 3); kicked total = M (e.g. 6, requiring a
     sacrificed controlled phased-in land).
   - Zero targets with empty allocation is allowed (CR 115.6).
   - Non-empty targets require unique refs and an exact mapping of positive
     integer shares summing to the active total (CR 601.2d).
   - Creates per-recipient amount prevention shields through the existing
     ``_apply_create_damage_prevention_shield`` ``allocations`` path.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
import re
from typing import Any

from ..announced_damage import (
    ANNOUNCED_DAMAGE_CONTEXT,
    DAMAGE_ALLOCATION_FIELD,
    DamageAllocationSpec,
)
from ..damage_source import REPRESENTED_DAMAGE_SOURCE_ZONES
from ..effect_runtime.damage_modifiers import _apply_create_damage_prevention_shield
from ..errors import GameRuleError
from ..kicked_target_model import KICKED_TARGET_CAPABILITY
from ..nonmana_kicker import NONMANA_KICKER_CAPABILITY
from ..object_query import ObjectQuerySpec, validate_chosen_damage_source_predicate
from ..zone_transition_model import ZoneTransitionKind


TEMPLATE = "kicker-sac-land-prevention-v1"
DIVIDED_PREVENTION_TEMPLATE = "kicked-divided-damage-prevention-v1"
MECHANIC = "kicker-sac-land-prevention"
OPERATION = "resolve_kicker_sac_land_prevention"
FIELD = "kicker_sac_land_prevention_version"
SPEC_FIELD = "kicker_sac_land_prevention"
VERSION = 1

MODE_COMBAT_SOURCE_ALL = "combat_source_all"
MODE_DIVIDED_AMOUNT = "divided_amount"

_KICKER_LINE_RE = re.compile(
    r"^Kicker(?:\u2014|--|-)\s*Sacrifice a land\.(?:\s*\([^)]*\))?$",
    re.IGNORECASE,
)
_COMBAT_ALL_RE = re.compile(
    r"^Prevent all combat damage target creature would deal this turn\. "
    r"If this spell was kicked, prevent all combat damage another target creature would deal this turn\.?$",
    re.IGNORECASE,
)
_DIVIDED_AMOUNT_RE = re.compile(
    r"^Prevent the next (?P<base>[1-9][0-9]*) damage that would be dealt this turn to "
    r"any number of targets, divided as you choose\. "
    r"If this spell was kicked, prevent the next (?P<kicked>[1-9][0-9]*) damage this way instead\.?$",
    re.IGNORECASE,
)

CORE_MECHANICS: tuple[str, ...] = (
    "kicker",
    "cr-115-targets",
    "cr-615-prevention-effects",
    "fixed-resolution-public-condition",
    "fixed-cast-fact-condition",
)

FALLING_TIMBER_DEPENDENCIES: tuple[str, ...] = (
    NONMANA_KICKER_CAPABILITY,
    "casting.additional_cost.fixed_sacrifice",
    "damage.prevention.persistent_amount",
    "target.revalidate_resolution",
    "resolution.effect.public_condition",
    "resolution.effect.fixed_cast_fact",
    KICKED_TARGET_CAPABILITY,
)

POLLEN_REMEDY_DEPENDENCIES: tuple[str, ...] = (
    NONMANA_KICKER_CAPABILITY,
    "casting.additional_cost.fixed_sacrifice",
    "damage.prevention.persistent_amount",
    "target.revalidate_resolution",
    "resolution.effect.public_condition",
    "resolution.effect.fixed_cast_fact",
)

DIVIDED_PREVENTION_MECHANICS: tuple[str, ...] = (
    "fixed-resolution-public-condition",
    "fixed-cast-fact-condition",
    "cr-615-prevention-effects",
    "cr-115-targets",
)

DIVIDED_PREVENTION_DEPENDENCIES: tuple[str, ...] = (
    "damage.batch.announced_allocation",
    "damage.prevention.persistent_amount",
    "resolution.effect.fixed_cast_fact",
    "resolution.effect.public_condition",
    "target.revalidate_resolution",
)


@dataclass(frozen=True, slots=True)
class KickerSacLandPreventionSpec:
    """Closed specification for a kicker-sacrifice-land prevention spell."""

    mode: str
    base_amount: int | None = None
    kicked_amount: int | None = None

    def __post_init__(self) -> None:
        if self.mode == MODE_COMBAT_SOURCE_ALL:
            if self.base_amount is not None or self.kicked_amount is not None:
                raise ValueError("combat_source_all mode forbids numeric amounts")
        elif self.mode == MODE_DIVIDED_AMOUNT:
            if (
                type(self.base_amount) is not int
                or self.base_amount < 1
                or type(self.kicked_amount) is not int
                or self.kicked_amount <= self.base_amount
            ):
                raise ValueError("divided_amount requires positive ints with kicked_amount > base_amount")
        else:
            raise ValueError(f"Unsupported kicker_sac_land_prevention mode: {self.mode!r}")

    def dependencies(self) -> tuple[str, ...]:
        if self.mode == MODE_COMBAT_SOURCE_ALL:
            return FALLING_TIMBER_DEPENDENCIES
        return POLLEN_REMEDY_DEPENDENCIES

    def total_for(self, kicked: bool) -> int:
        if self.mode != MODE_DIVIDED_AMOUNT or self.base_amount is None or self.kicked_amount is None:
            raise ValueError("total_for requires divided_amount mode")
        return self.kicked_amount if kicked else self.base_amount


@dataclass(frozen=True, slots=True)
class KickerSacLandPreventionResult:
    """Structured outcome returned by resolve_kicker_sac_land_prevention."""

    mode: str
    kicked: bool
    sacrificed_land_ref: str | None
    resolved_targets: tuple[str, ...]
    skipped_targets: tuple[str, ...]
    shield_ids: tuple[str, ...]
    allocations: tuple[tuple[str, int], ...]


def _creature_source_predicate() -> dict[str, Any]:
    return validate_chosen_damage_source_predicate(
        ObjectQuerySpec(
            zones=REPRESENTED_DAMAGE_SOURCE_ZONES,
            types_all=("creature",),
            known_to_actor=True,
        )
    ).to_dict()


def compile_kicker_sac_land_prevention(printed_text: str) -> KickerSacLandPreventionSpec | None:
    """Parse exact kicker-sacrifice-land prevention text, or return None."""
    if not isinstance(printed_text, str):
        return None
    lines = [" ".join(line.split()) for line in printed_text.splitlines() if line.strip()]
    if len(lines) != 2:
        return None
    if _KICKER_LINE_RE.fullmatch(lines[0]) is None:
        return None
    body = lines[1]
    if _COMBAT_ALL_RE.fullmatch(body) is not None:
        return KickerSacLandPreventionSpec(mode=MODE_COMBAT_SOURCE_ALL)
    match = _DIVIDED_AMOUNT_RE.fullmatch(body)
    if match is not None:
        base = int(match.group("base"))
        kicked = int(match.group("kicked"))
        if kicked <= base:
            return None
        return KickerSacLandPreventionSpec(
            mode=MODE_DIVIDED_AMOUNT,
            base_amount=base,
            kicked_amount=kicked,
        )
    return None


def validate_kicker_sac_land_targets(
    spec: KickerSacLandPreventionSpec,
    *,
    kicked: bool,
    target_refs: Sequence[str],
    allocations: Mapping[str, int] | None = None,
) -> dict[str, int]:
    """Validate announced targets and division shares before cost payment."""
    if type(kicked) is not bool:
        raise GameRuleError("kicked flag must be a strict boolean")
    refs = tuple(target_refs)
    if any(type(ref) is not str or not ref for ref in refs):
        raise GameRuleError("Target references must be nonempty strings")
    if len(refs) != len(set(refs)):
        raise GameRuleError("Target references must be distinct")

    if spec.mode == MODE_COMBAT_SOURCE_ALL:
        expected = 2 if kicked else 1
        if len(refs) != expected:
            raise GameRuleError(
                f"Expected exactly {expected} distinct creature target(s), got {len(refs)}"
            )
        if allocations is not None:
            raise GameRuleError("combat_source_all does not accept damage allocations")
        return {}

    total = spec.total_for(kicked)
    if not refs:
        if allocations:
            raise GameRuleError("Zero-target divided prevention requires an empty allocation")
        return {}
    if not isinstance(allocations, Mapping):
        raise GameRuleError("Divided prevention requires an allocation mapping matching targets")
    if set(allocations.keys()) != set(refs):
        raise GameRuleError("Divided prevention allocation keys must match chosen targets exactly")
    cleaned: dict[str, int] = {}
    for ref in refs:
        share = allocations[ref]
        if type(share) is not int or share < 1:
            raise GameRuleError("Each divided prevention share must be a positive integer")
        cleaned[ref] = share
    if sum(cleaned.values()) != total:
        raise GameRuleError(
            f"Divided prevention shares must sum to {total}, got {sum(cleaned.values())}"
        )
    return cleaned


def _find_card_by_ref(host: Any, ref: str) -> Any | None:
    for card in host.state.cards.values():
        if card.ref == ref:
            return card
    return None


def _is_creature_on_battlefield(host: Any, card: Any | None) -> bool:
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    return "creature" in types


def _validate_sacrifice_land(host: Any, actor: str, land_ref: str | None) -> Any:
    if not isinstance(land_ref, str) or not land_ref:
        raise GameRuleError("Kicked spell requires a controlled land to sacrifice")
    card = _find_card_by_ref(host, land_ref)
    if card is None or card.zone != "battlefield" or card.phased_out:
        raise GameRuleError(f"Land to sacrifice is not an active battlefield permanent: {land_ref!r}")
    if card.controller != actor:
        raise GameRuleError(f"Seat {actor!r} does not control land {land_ref!r}")
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    if "land" not in types:
        raise GameRuleError(f"Sacrificed kicker cost permanent is not a land: {land_ref!r}")
    return card


def _is_legal_damage_recipient(host: Any, ref: str) -> bool:
    player = host.state.players.get(ref)
    if player is not None:
        return bool(player.in_game)
    card = _find_card_by_ref(host, ref)
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    return bool(types.intersection({"creature", "planeswalker", "battle"}))


def _install_prevention_shields(
    host: Any,
    *,
    actor: str,
    source_ref: str,
    spec: KickerSacLandPreventionSpec,
    resolved: Sequence[str],
    cleaned_alloc: Mapping[str, int],
) -> tuple[list[str], list[tuple[str, int]]]:
    shield_ids: list[str] = []
    committed_allocs: list[tuple[str, int]] = []
    if spec.mode == MODE_COMBAT_SOURCE_ALL:
        predicate = _creature_source_predicate()
        for ref in resolved:
            created = _apply_create_damage_prevention_shield(
                host,
                {
                    "op": "create_damage_prevention_shield",
                    "source": source_ref,
                    "subject": "*",
                    "chosen_source": ref,
                    "source_predicate": predicate,
                    "mode": "all",
                    "duration": "until_end_of_turn",
                    "damage_kind": "combat",
                },
                actor=actor,
                operation="create_damage_prevention_shield",
                reason=source_ref,
            )
            if isinstance(created, list):
                shield_ids.extend(created)
            elif created:
                shield_ids.append(created)
        return shield_ids, committed_allocs

    live_alloc = {ref: cleaned_alloc[ref] for ref in resolved}
    if live_alloc:
        created = _apply_create_damage_prevention_shield(
            host,
            {
                "op": "create_damage_prevention_shield",
                "source": source_ref,
                "mode": "amount",
                "amount": sum(live_alloc.values()),
                "duration": "until_end_of_turn",
                "allocations": live_alloc,
            },
            actor=actor,
            operation="create_damage_prevention_shield",
            reason=source_ref,
        )
        if isinstance(created, list):
            shield_ids.extend(created)
        elif created:
            shield_ids.append(created)
        committed_allocs = sorted(live_alloc.items())
    return shield_ids, committed_allocs


def resolve_kicker_sac_land_prevention(
    host: Any,
    *,
    actor: str,
    source_ref: str,
    spec: KickerSacLandPreventionSpec,
    kicked: bool,
    target_refs: Sequence[str],
    allocations: Mapping[str, int] | None = None,
    sacrifice_land_ref: str | None = None,
    require_cast_targets_legal: bool = True,
) -> KickerSacLandPreventionResult:
    """Validate, pay optional land sacrifice, and install prevention shields.

    All validation occurs before any state mutation so illegal casts fail
    closed with an unchanged ``authoritative_state_hash``.
    """
    from ..zone_transitions import ZoneTransitionOwner

    cleaned_alloc = validate_kicker_sac_land_targets(
        spec,
        kicked=kicked,
        target_refs=target_refs,
        allocations=allocations,
    )
    land_card = None
    if kicked:
        land_card = _validate_sacrifice_land(host, actor, sacrifice_land_ref)
    elif sacrifice_land_ref is not None:
        raise GameRuleError("Unkicked spell cannot pay the land-sacrifice kicker cost")

    resolved: list[str] = []
    skipped: list[str] = []
    for ref in target_refs:
        if spec.mode == MODE_COMBAT_SOURCE_ALL:
            legal = _is_creature_on_battlefield(host, _find_card_by_ref(host, ref))
        else:
            legal = _is_legal_damage_recipient(host, ref)
        if legal:
            resolved.append(ref)
        else:
            if require_cast_targets_legal:
                raise GameRuleError(f"Illegal target for {spec.mode}: {ref!r}")
            skipped.append(ref)

    sacrificed_ref: str | None = None
    if land_card is not None:
        ZoneTransitionOwner(host).move_card(
            land_card.object_id,
            "graveyard",
            reason=f"{source_ref}:kicker_sacrifice_land",
            semantic_events=True,
            transition_kind=ZoneTransitionKind.SACRIFICE,
        )
        sacrificed_ref = land_card.ref

    shield_ids, committed_allocs = _install_prevention_shields(
        host,
        actor=actor,
        source_ref=source_ref,
        spec=spec,
        resolved=resolved,
        cleaned_alloc=cleaned_alloc,
    )
    return KickerSacLandPreventionResult(
        mode=spec.mode,
        kicked=kicked,
        sacrificed_land_ref=sacrificed_ref,
        resolved_targets=tuple(resolved),
        skipped_targets=tuple(skipped),
        shield_ids=tuple(shield_ids),
        allocations=tuple(committed_allocs),
    )


def divided_prevention_target_schema(total: int) -> dict[str, Any]:
    """Return the exact CR 601.2d any-target divided-prevention schema."""
    if type(total) is not int or total < 1:
        raise ValueError("Divided prevention total must be a positive integer")
    return {
        "groups": [
            {
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "damageable",
                "min": 0,
                "max": total,
            }
        ],
        DAMAGE_ALLOCATION_FIELD: DamageAllocationSpec(total).to_dict(),
    }


def compile_kicked_divided_prevention_clause(
    text: str,
) -> tuple[str, tuple[dict[str, Any], ...], dict[str, Any], tuple[str, ...]] | None:
    """Compile a kicked divided-amount damage prevention sentence."""
    if not isinstance(text, str):
        return None
    normalized = " ".join(text.split())
    match = _DIVIDED_AMOUNT_RE.fullmatch(normalized)
    if match is None:
        return None
    base = int(match.group("base"))
    kicked = int(match.group("kicked"))
    if kicked <= base:
        return None
    effect = {
        "op": "create_damage_prevention_shield",
        FIELD: VERSION,
        "base_amount": base,
        "kicked_amount": kicked,
        "source": "$source",
        "mode": "amount",
        "duration": "until_end_of_turn",
    }
    return (
        DIVIDED_PREVENTION_TEMPLATE,
        (effect,),
        divided_prevention_target_schema(kicked),
        DIVIDED_PREVENTION_MECHANICS,
    )


_EFFECT_KEYS = frozenset(
    {"op", FIELD, "base_amount", "kicked_amount", "source", "mode", "duration"}
)


def extract_kicked_divided_prevention_effect(
    effects: Sequence[Any],
) -> Mapping[str, Any] | None:
    """Return the validated divided-prevention effect, or None if absent."""
    tagged = [
        eff for eff in (effects or ())
        if isinstance(eff, Mapping) and FIELD in eff
    ]
    if not tagged:
        return None
    if len(effects) != 1 or len(tagged) != 1:
        raise ValueError("Kicked divided prevention must be a single standalone effect")
    eff = tagged[0]
    if set(eff.keys()) != _EFFECT_KEYS:
        raise ValueError("Kicked divided prevention effect fields are malformed")
    if (
        eff["op"] != "create_damage_prevention_shield"
        or type(eff[FIELD]) is not int
        or eff[FIELD] != VERSION
        or eff["source"] != "$source"
        or eff["mode"] != "amount"
        or eff["duration"] != "until_end_of_turn"
    ):
        raise ValueError("Kicked divided prevention effect metadata is malformed")
    base = eff["base_amount"]
    kicked = eff["kicked_amount"]
    if type(base) is not int or base < 1 or type(kicked) is not int or kicked <= base:
        raise ValueError("Kicked divided prevention requires positive ints with kicked > base")
    return eff


def kicked_divided_prevention_node_capabilities(
    *,
    effects: Sequence[Any],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Sequence[str],
) -> tuple[str, ...]:
    """Return existing capability dependencies for a kicked divided-prevention node."""
    try:
        eff = extract_kicked_divided_prevention_effect(effects)
    except (TypeError, ValueError):
        return ()
    if eff is None:
        return ()
    expected = divided_prevention_target_schema(eff["kicked_amount"])
    if not isinstance(target_schema, Mapping) or dict(target_schema) != expected:
        return ()
    if not set(DIVIDED_PREVENTION_MECHANICS).issubset(set(mechanic_ids)):
        return ()
    return DIVIDED_PREVENTION_DEPENDENCIES


def bind_kicked_divided_prevention_option(
    program: Any,
    option: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind the exact base or kicked division schema to one cast cost option."""
    eff = extract_kicked_divided_prevention_effect(getattr(program, "effects", ()))
    if eff is None:
        return None
    kicked = option.get("kind") == "kicker"
    total = eff["kicked_amount"] if kicked else eff["base_amount"]
    expected = divided_prevention_target_schema(total)
    existing = option.get("target_schema")
    if existing is not None and dict(existing) != expected:
        raise ValueError("Kicked divided prevention option changed its target schema")
    return {**deepcopy(dict(option)), "target_schema": expected}


def execute_kicked_divided_prevention(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> None:
    """Resolve one sealed kicked divided-prevention spell instruction."""
    eff = extract_kicked_divided_prevention_effect((raw_effect,))
    if eff is None:
        raise ValueError("Missing kicked divided prevention effect")
    context = getattr(item, "context", None)
    if not isinstance(context, Mapping) or context.get("targets_revalidated") is not True:
        raise ValueError("Kicked divided prevention requires revalidated target slots")
    kicked = context.get("kicked")
    if type(kicked) is not bool:
        raise ValueError("Kicked divided prevention requires a strict boolean kicked fact")
    total = eff["kicked_amount"] if kicked else eff["base_amount"]
    targets = tuple(getattr(item, "targets", ()))
    shares = DamageAllocationSpec(total).read_announcement(
        context.get(ANNOUNCED_DAMAGE_CONTEXT),
        count=len(targets),
    )
    live_alloc: dict[str, int] = {}
    for ref, share in zip(targets, shares, strict=True):
        if ref is None:
            continue
        if type(ref) is not str or not ref or ref in live_alloc:
            raise ValueError("Kicked divided prevention requires distinct live targets")
        live_alloc[ref] = share
    effect_payload: dict[str, Any] = {
        "op": "create_damage_prevention_shield",
        "source": item.ref,
        "mode": "amount",
        "amount": sum(live_alloc.values()),
        "duration": "until_end_of_turn",
    }
    if live_alloc:
        effect_payload["allocations"] = live_alloc
    _apply_create_damage_prevention_shield(
        host,
        effect_payload,
        actor=item.controller,
        operation="create_damage_prevention_shield",
        reason=item.ref,
    )


def kicker_sac_land_prevention_capabilities(spec: KickerSacLandPreventionSpec) -> tuple[str, ...]:
    """Return existing capability dependencies for ``spec`` (zero new caps)."""
    return spec.dependencies()


__all__ = [
    "CORE_MECHANICS",
    "DIVIDED_PREVENTION_DEPENDENCIES",
    "DIVIDED_PREVENTION_MECHANICS",
    "DIVIDED_PREVENTION_TEMPLATE",
    "FALLING_TIMBER_DEPENDENCIES",
    "FIELD",
    "KickerSacLandPreventionResult",
    "KickerSacLandPreventionSpec",
    "MECHANIC",
    "MODE_COMBAT_SOURCE_ALL",
    "MODE_DIVIDED_AMOUNT",
    "OPERATION",
    "POLLEN_REMEDY_DEPENDENCIES",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "bind_kicked_divided_prevention_option",
    "compile_kicked_divided_prevention_clause",
    "compile_kicker_sac_land_prevention",
    "divided_prevention_target_schema",
    "execute_kicked_divided_prevention",
    "extract_kicked_divided_prevention_effect",
    "kicked_divided_prevention_node_capabilities",
    "kicker_sac_land_prevention_capabilities",
    "resolve_kicker_sac_land_prevention",
    "validate_kicker_sac_land_targets",
]
