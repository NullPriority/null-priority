"""Neutral runtime and capability helper for combat land animation using source power.

CR 107.1b, 115.1, 205.1a, 205.1b, 208.3, 603.3, 608.2b, 608.2h, 611.2c, 613.1d, 613.1f, 613.4b:
"At the beginning of combat on your turn, up to one target land you control
becomes an X/X <Subtypes> creature [with <keywords>] until end of turn,
where X is <self>'s power. It's still a land."
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_model import ContinuousEffectDuration
from ..continuous_effect_state import (
    RUNTIME_SOURCE_CONTINUITY_FIELD,
    ContinuousEffectStateError,
    ResolutionContinuousComponent,
    ResolutionEffectSource,
    create_resolution_continuous_effect_components,
)
from ..creature_subtypes import canonical_creature_subtype
from ..errors import GameRuleError
from ..keyword_abilities import (
    FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES,
    FIXED_CHARACTERISTIC_KEYWORDS,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..resolution_characteristic_model import (
    CHARACTERISTIC_OPERATION,
    FixedResolutionCharacteristicsSpec,
)
from .effect_shape_walkers import contains_nested_key


FIELD = "animate_land_source_power_version"
VERSION = 1
SPEC_FIELD = "animate_land_source_power"
LKI_CONTEXT_FIELD = "animate_land_source_power_lki"
MECHANIC = "animate-land-source-power-until-eot"
TEMPLATE = "combat-animate-land-source-power-v1"
EVENT = "step.begin"
ACTIVE_ZONE = "battlefield"

# Reuses existing trusted capabilities (all supported on traditional,
# commander_duel, and commander_review). No new capability ID required.
BASE_DEPENDENCIES = (
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "quantity_expression.scalar_effect_amount",
    "target.revalidate_resolution",
    "trigger.placement.apnap",
)

CORE_MECHANICS = (
    "cr-115-targets",
    "cr-611-continuous-effects",
    "scalar-effect-amount",
    MECHANIC,
)

_ALLOWED_SPEC_KEYS = frozenset(
    {
        "creature_subtypes",
        "keywords",
        "up_to",
        "retain_types",
        "retain_creature_subtypes",
    }
)
_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, "card", SPEC_FIELD})
_RUNTIME_EFFECT_KEYS = frozenset(
    {"_runtime_source", "reason", RUNTIME_SOURCE_CONTINUITY_FIELD}
)
_ALLOWED_TARGET_KEYS = frozenset(
    {"zones", "categories", "types_any", "controller_relation", "up_to"}
)
_ALLOWED_LKI_KEYS = frozenset({"schema_version", "source", "departure_power"})


def _canonicalize_subtype(raw: Any) -> str:
    if type(raw) is not str:
        raise ValueError("Creature subtype must be a string")
    canonical = canonical_creature_subtype(raw)
    if canonical is None:
        raise ValueError(f"Unknown creature subtype: {raw!r}")
    titled = canonical.title()
    if raw != titled:
        raise ValueError(f"Creature subtype must be canonical title case: {raw!r}")
    return titled


def _canonicalize_keyword(raw: Any) -> str:
    if type(raw) is not str or raw not in FIXED_CHARACTERISTIC_KEYWORDS:
        raise ValueError(f"Unsupported animation keyword: {raw!r}")
    return raw


@dataclass(frozen=True, slots=True)
class AnimateLandSourcePowerSpec:
    """Closed spec for animating up to one controlled land into an X/X creature until EOT."""

    creature_subtypes: tuple[str, ...] = ("Elemental",)
    keywords: tuple[str, ...] = ()
    up_to: int = 1
    retain_types: bool = True
    retain_creature_subtypes: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.creature_subtypes, tuple) or not (1 <= len(self.creature_subtypes) <= 3):
            raise ValueError("Animation requires 1 to 3 canonical creature subtypes")
        normalized_subtypes = tuple(_canonicalize_subtype(s) for s in self.creature_subtypes)
        if len(set(normalized_subtypes)) != len(normalized_subtypes):
            raise ValueError("Animation creature subtypes must be distinct")

        if not isinstance(self.keywords, tuple) or len(self.keywords) > 3:
            raise ValueError("Animation supports 0 to 3 canonical keywords")
        normalized_keywords = tuple(_canonicalize_keyword(k) for k in self.keywords)
        if len(set(normalized_keywords)) != len(normalized_keywords):
            raise ValueError("Animation keywords must be distinct")

        if type(self.up_to) is not int or self.up_to != 1:
            raise ValueError("Animation requires up_to == 1")
        if type(self.retain_types) is not bool or self.retain_types is not True:
            raise ValueError("Retaining land animation requires retain_types=True")
        if type(self.retain_creature_subtypes) is not bool:
            raise ValueError("retain_creature_subtypes must be a strict boolean")

    def to_dict(self) -> dict[str, Any]:
        return {
            "creature_subtypes": list(self.creature_subtypes),
            "keywords": list(self.keywords),
            "up_to": self.up_to,
            "retain_types": self.retain_types,
            "retain_creature_subtypes": self.retain_creature_subtypes,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> AnimateLandSourcePowerSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Animation spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Animation spec has invalid keys")
        subtypes = data["creature_subtypes"]
        keywords = data["keywords"]
        if not isinstance(subtypes, (list, tuple)) or not isinstance(keywords, (list, tuple)):
            raise ValueError("Animation subtypes and keywords must be sequences")
        return cls(
            creature_subtypes=tuple(subtypes),
            keywords=tuple(keywords),
            up_to=data["up_to"],
            retain_types=data["retain_types"],
            retain_creature_subtypes=data["retain_creature_subtypes"],
        )

    def layer_spec(self, power: int) -> FixedResolutionCharacteristicsSpec:
        """Build the canonical Layer 4/6/7b spec for clamped nonnegative ``power``."""
        if type(power) is not int or power < 0:
            raise ValueError("Animation base power/toughness must be a nonnegative integer")
        return FixedResolutionCharacteristicsSpec(
            card_types=("Creature",),
            creature_subtypes=self.creature_subtypes,
            colors=None,
            retain_types=self.retain_types,
            retain_creature_subtypes=self.retain_creature_subtypes,
            remove_all_abilities=False,
            keywords=self.keywords,
            base_power=power,
            base_toughness=power,
        )

    def capability_dependencies(self) -> tuple[str, ...]:
        """Return deduplicated trusted capability IDs covering this animation spec."""
        caps: list[str] = list(BASE_DEPENDENCIES)
        for keyword in self.keywords:
            for cap in FIXED_CHARACTERISTIC_KEYWORD_CAPABILITIES[keyword]:
                if cap not in caps:
                    caps.append(cap)
        return tuple(caps)


def combat_begin_condition() -> dict[str, Any]:
    """Return the canonical 'beginning of combat on your turn' event condition."""
    from ..counter_placement_sets import SOURCE_POWER_COMBAT_COUNTER_CONDITION

    return thaw_value(SOURCE_POWER_COMBAT_COUNTER_CONDITION)


def clamped_animation_power(power: int) -> int:
    """CR 107.1b: negative effective power produces a 0/0 animated creature."""
    if type(power) is not int:
        raise ValueError("Source power must be an exact integer")
    return power if power > 0 else 0


def animate_land_source_power_target_schema(*, up_to: int = 1) -> dict[str, Any]:
    """Return the exact target schema for 'up to one target land you control'."""
    if type(up_to) is not int or up_to != 1:
        raise ValueError("Target schema requires up_to == 1")
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["land"],
        "controller_relation": "you",
        "up_to": up_to,
    }


def animate_land_source_power_effect(
    *,
    creature_subtypes: Sequence[str] = ("Elemental",),
    keywords: Sequence[str] = (),
    up_to: int = 1,
    retain_creature_subtypes: bool = False,
) -> dict[str, Any]:
    """Build the closed effect dict for combat source-power land animation."""
    spec = AnimateLandSourcePowerSpec(
        creature_subtypes=tuple(creature_subtypes),
        keywords=tuple(keywords),
        up_to=up_to,
        retain_types=True,
        retain_creature_subtypes=retain_creature_subtypes,
    )
    return {
        "op": CHARACTERISTIC_OPERATION,
        FIELD: VERSION,
        "card": "$target.0",
        SPEC_FIELD: spec.to_dict(),
    }


def parse_animate_land_source_power_effect(
    effect: Any,
    *,
    resolved: bool = False,
) -> tuple[AnimateLandSourcePowerSpec, str | None]:
    """Validate and decode one closed animate-land-source-power effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Animation effect must be a mapping")
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping):
        raise ValueError("Animation effect must be a mapping")
    keys = set(raw)
    if not _ALLOWED_EFFECT_KEYS.issubset(keys):
        raise ValueError("Animation effect is missing required keys")
    extra = keys - _ALLOWED_EFFECT_KEYS
    if extra and (not resolved or not extra.issubset(_RUNTIME_EFFECT_KEYS)):
        raise ValueError("Animation effect contains unexpected keys")
    if (
        raw.get("op") != CHARACTERISTIC_OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Animation effect has invalid op or version")
    spec = AnimateLandSourcePowerSpec.from_dict(raw[SPEC_FIELD])
    card = raw["card"]
    if resolved:
        if card is not None and (type(card) is not str or not card or card.startswith("$")):
            raise ValueError("Resolved animation card must be None or a concrete object ref")
    else:
        if card != "$target.0":
            raise ValueError("Unresolved animation effect must reference '$target.0'")
    return spec, card


def _matches_target_schema(target_schema: Any, *, up_to: int = 1) -> bool:
    if not isinstance(target_schema, Mapping):
        return False
    raw = thaw_value(target_schema)
    if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_TARGET_KEYS:
        return False
    if type(raw.get("up_to")) is not int:
        return False
    return raw == animate_land_source_power_target_schema(up_to=up_to)


def animate_land_source_power_node_capabilities(
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] | None = None,
) -> tuple[str, ...]:
    """Return required trusted capabilities iff effects/schema match this owner exactly."""
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        spec, _ = parse_animate_land_source_power_effect(effects[0], resolved=False)
    except (KeyError, TypeError, ValueError):
        return ()
    if not _matches_target_schema(target_schema, up_to=spec.up_to):
        return ()
    if mechanic_ids is not None:
        mechanics = {str(m).casefold() for m in mechanic_ids}
        if MECHANIC not in mechanics:
            return ()
    return spec.capability_dependencies()


def _program_matches_trigger_shape(program: Any) -> bool:
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    condition = getattr(program, "event_condition", None)
    if not isinstance(condition, Mapping):
        return False
    return FrozenMap(thaw_value(condition)) == FrozenMap(combat_begin_condition())


def is_animate_land_source_power_program(program: Any) -> bool:
    """True iff ``program`` is a closed animate-land-source-power combat trigger."""
    if program is None:
        return False
    effects = getattr(program, "effects", ()) or ()
    if not contains_nested_key((effects,), FIELD):
        return False
    try:
        return bool(animate_land_source_power_runtime_dependencies(program))
    except ValueError:
        return False


def animate_land_source_power_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    coverage = set(getattr(program, "coverage", ()) or ())
    if MECHANIC not in coverage and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = animate_land_source_power_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_matches_trigger_shape(program):
        raise ValueError(
            "Animate-land-source-power requires its exact controlled beginning-of-combat trigger program"
        )
    return required


def _read_lki_entry(entry: Any) -> tuple[str, str, int | None]:
    if not isinstance(entry, Mapping):
        raise ValueError("Animation LKI context entry must be a mapping")
    raw = thaw_value(entry)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_LKI_KEYS
        or type(raw.get("schema_version")) is not int
        or raw.get("schema_version") != 1
    ):
        raise ValueError("Animation LKI context entry has invalid schema")
    source = raw["source"]
    if (
        not isinstance(source, Mapping)
        or set(source) != {"object_id", "logical_object_id"}
        or any(type(source.get(k)) is not str or not source[k] for k in ("object_id", "logical_object_id"))
    ):
        raise ValueError("Animation LKI source identity is malformed")
    dep_power = raw["departure_power"]
    if dep_power is not None and type(dep_power) is not int:
        raise ValueError("Animation LKI departure_power must be None or an exact integer")
    return source["object_id"], source["logical_object_id"], dep_power


def _read_effective_source_power(host: Any, card: Any, *, characteristics: Mapping[str, Any] | None = None) -> int:
    """Read effective Layer 7 power of ``card`` (CR 208.3/107.2: noncreature -> 0)."""
    from ..creature_power_damage import occurrence_creature_power_snapshot

    snapshot = occurrence_creature_power_snapshot(host, card, characteristics=characteristics)
    power = snapshot.get("power")
    if type(power) is not int:
        raise GameRuleError("Source effective power must be an exact integer")
    return power


def capture_animate_land_source_lki(
    host: Any,
    source: Any,
    program: Any,
    characteristics: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Seed source identity and LKI slot when a matching combat trigger fires.

    If the source is already off the battlefield at capture time, ``departure_power``
    is sealed immediately using the canonical occurrence power snapshot.
    """
    if not is_animate_land_source_power_program(program):
        return {}
    object_id = getattr(source, "object_id", None)
    logical_object_id = getattr(source, "logical_object_id", None)
    if type(object_id) is not str or not object_id or type(logical_object_id) is not str or not logical_object_id:
        raise ValueError("Animation trigger source requires object_id and logical_object_id")
    departure_power: int | None = None
    if getattr(source, "zone", None) != "battlefield" or getattr(source, "phased_out", False):
        departure_power = _read_effective_source_power(host, source, characteristics=characteristics)
    return {
        "source_logical_object_id": logical_object_id,
        LKI_CONTEXT_FIELD: {
            "schema_version": 1,
            "source": {
                "object_id": object_id,
                "logical_object_id": logical_object_id,
            },
            "departure_power": departure_power,
        },
    }


def pin_animate_land_source_departures(
    host: Any,
    cards: Sequence[Any],
    *,
    error_type: type[Exception] = GameRuleError,
) -> None:
    """Pin source effective power onto pending/stack triggers when the source leaves the battlefield."""
    departing = {
        card.logical_object_id: card
        for card in cards
        if getattr(card, "zone", None) == "battlefield"
    }
    if not departing:
        return

    def _capture(context: Mapping[str, Any]) -> dict[str, Any] | None:
        entry = context.get(LKI_CONTEXT_FIELD)
        object_id, logical_object_id, dep_power = _read_lki_entry(entry)
        if dep_power is not None:
            return None
        source = departing.get(logical_object_id)
        if source is None or source.object_id != object_id:
            return None
        power = _read_effective_source_power(host, source)
        return {
            "schema_version": 1,
            "source": {
                "object_id": object_id,
                "logical_object_id": logical_object_id,
            },
            "departure_power": power,
        }

    from ..trigger_processing import pin_trigger_context_entry

    try:
        pin_trigger_context_entry(host, LKI_CONTEXT_FIELD, _capture)
    except (TypeError, ValueError, KeyError, GameRuleError) as exc:
        raise error_type(str(exc)) from exc


def bind_animate_land_source_power(host: Any, item: Any, effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind ``card`` for an optional up-to-one target animation during stack preparation."""
    from ..selection.target_query import target_identity_matches_snapshot

    parse_animate_land_source_power_effect(effect, resolved=False)
    targets = tuple(getattr(item, "targets", ()) or ())
    if not targets:
        return {**effect, "card": None}
    if len(targets) != 1:
        raise ValueError("Animate-land-source-power accepts at most one target")
    ref = targets[0]
    context = getattr(item, "context", None) or {}
    if context.get("targets_revalidated") is True:
        snapshot = (context.get("target_snapshots") or {}).get(ref, {})
        if not target_identity_matches_snapshot(host, ref, snapshot):
            return {**effect, "card": None}
    return {**effect, "card": ref}


def resolve_animate_land_source_power_value(
    host: Any,
    *,
    source_object_id: str | None,
    source_logical_object_id: str | None,
    item: Any | None = None,
) -> tuple[int, bool]:
    """Return ``(raw_power, used_lki)`` reading live power or CR 608.2h LKI power."""
    if source_object_id and source_logical_object_id:
        source = host.state.cards.get(source_object_id)
        if (
            source is not None
            and source.zone == "battlefield"
            and not source.phased_out
            and source.logical_object_id == source_logical_object_id
        ):
            return _read_effective_source_power(host, source), False

    if item is not None:
        context = getattr(item, "context", None) or {}
        if LKI_CONTEXT_FIELD in context:
            try:
                entry_oid, entry_lid, dep_power = _read_lki_entry(context[LKI_CONTEXT_FIELD])
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
            if (
                source_object_id is not None
                and entry_oid != source_object_id
            ) or (
                source_logical_object_id is not None
                and entry_lid != source_logical_object_id
            ):
                raise GameRuleError("Animation LKI entry does not match the trigger source")
            if dep_power is not None:
                return dep_power, True

    raise GameRuleError("Departed animation source requires its pinned last known power")


def apply_animate_land_source_power(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str,
) -> list[str]:
    """Apply canonical Layer 4/6/7b EOT land animation using live or LKI source power."""
    try:
        spec, card_ref = parse_animate_land_source_power_effect(effect, resolved=True)
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc

    # 0 targets chosen or stale/fizzled target -> clean no-op (CR 608.2b).
    if card_ref is None:
        return []

    try:
        land = host._resolve_object(actor, card_ref, zones={"battlefield"})
    except GameRuleError:
        return []

    if land.phased_out or land.controller != actor:
        return []
    card_types = {str(t).casefold() for t in host._effective_type_parts(land)[0]}
    if "land" not in card_types:
        return []

    try:
        source = ResolutionEffectSource.from_effect(effect)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc

    item = next(
        (entry for entry in host.state.stack if getattr(entry, "ref", None) == source.stack_ref),
        None,
    )
    raw_power, used_lki = resolve_animate_land_source_power_value(
        host,
        source_object_id=source.object_id,
        source_logical_object_id=source.logical_object_id,
        item=item,
    )
    clamped = clamped_animation_power(raw_power)
    layer_spec = spec.layer_spec(clamped)
    components = tuple(
        ResolutionContinuousComponent(layer, sublayer, operations)
        for layer, sublayer, operations in layer_spec.layer_operations()
    )
    try:
        create_resolution_continuous_effect_components(
            host,
            source=source,
            targets=(land,),
            components=components,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
    except ContinuousEffectStateError as exc:
        raise GameRuleError(str(exc)) from exc

    host._log(
        actor,
        "permanent.characteristics",
        "Land animated until end of turn.",
        {
            "objects": [land.ref],
            "power": clamped,
            "toughness": clamped,
            "source_power": raw_power,
            "used_lki": used_lki,
            "creature_subtypes": list(spec.creature_subtypes),
            "keywords": list(spec.keywords),
            "retain_types": spec.retain_types,
            "reason": reason,
        },
        importance=1,
        changed_objects=[land.object_id],
    )
    return [land.ref]


__all__ = [
    "ACTIVE_ZONE",
    "AnimateLandSourcePowerSpec",
    "BASE_DEPENDENCIES",
    "CORE_MECHANICS",
    "EVENT",
    "FIELD",
    "LKI_CONTEXT_FIELD",
    "MECHANIC",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "animate_land_source_power_effect",
    "animate_land_source_power_node_capabilities",
    "animate_land_source_power_runtime_dependencies",
    "animate_land_source_power_target_schema",
    "apply_animate_land_source_power",
    "bind_animate_land_source_power",
    "capture_animate_land_source_lki",
    "clamped_animation_power",
    "combat_begin_condition",
    "is_animate_land_source_power_program",
    "parse_animate_land_source_power_effect",
    "pin_animate_land_source_departures",
    "resolve_animate_land_source_power_value",
]
