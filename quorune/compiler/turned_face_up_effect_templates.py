"""Neutral compiler templates and closed validators for source turn-face-up triggers.

Matches the three general self turn-face-up triggered-ability wordings:
1. Changing the single target of target spell or ability with a single target.
2. Optionally exchanging control of target creature you control and target
   creature an opponent controls.
3. Countering target spell, exiling it instead of putting it into its owner's
   graveyard if countered that way, and granting permission to cast that card
   without paying its mana cost for as long as it remains exiled (``allow_land=False``).

Runtime resolution delegates to the existing neutral primitives in
``quorune.rules.p2_morph_flip_triggers`` without duplicating state mutation.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..face_up_effect_model import TURN_FACE_UP_EVENT
from ..replacement.immutable import thaw_value
from ..rules.spell_closure_common import fixed_any_spell_target_schema
from ..rules.p2_morph_flip_triggers import (
    CAPABILITY_COUNTER_EXILE_FREE_CAST,
    CAPABILITY_OPTIONAL_CONTROL_EXCHANGE,
    CAPABILITY_RETARGET_SINGLE_TARGET,
    MorphFlipTriggerBinding,
    MorphFlipTriggerKind,
)
from ..stack_target_change_model import SingleStackTargetChangeSpec
from ..util import stable_json


SOURCE_TURNED_FACE_UP_VARIANT = "source_turned_face_up"

SOURCE_TURN_UP_RETARGET_FIELD = "source_turn_up_retarget"
SOURCE_TURN_UP_CONTROL_EXCHANGE_FIELD = "source_turn_up_control_exchange"
SOURCE_TURN_UP_COUNTER_EXILE_FIELD = "source_turn_up_counter_exile"

_ALL_MARKERS = frozenset(
    {
        SOURCE_TURN_UP_RETARGET_FIELD,
        SOURCE_TURN_UP_CONTROL_EXCHANGE_FIELD,
        SOURCE_TURN_UP_COUNTER_EXILE_FIELD,
    }
)

RETARGET_SINGLE_TARGET_TEMPLATE = "source-turn-up-retarget-single-target-v1"
OPTIONAL_CONTROL_EXCHANGE_TEMPLATE = "source-turn-up-optional-control-exchange-v1"
COUNTER_EXILE_FREE_CAST_TEMPLATE = "source-turn-up-counter-exile-free-cast-v1"

RETARGET_SINGLE_TARGET_MECHANIC = "source-turn-up-retarget-single-target"
OPTIONAL_CONTROL_EXCHANGE_MECHANIC = "source-turn-up-optional-control-exchange"
COUNTER_EXILE_FREE_CAST_MECHANIC = "source-turn-up-counter-exile-free-cast"

_ALL_MECHANICS = frozenset(
    {
        RETARGET_SINGLE_TARGET_MECHANIC,
        OPTIONAL_CONTROL_EXCHANGE_MECHANIC,
        COUNTER_EXILE_FREE_CAST_MECHANIC,
    }
)

_ALL_CAPABILITIES = frozenset(
    {
        CAPABILITY_RETARGET_SINGLE_TARGET,
        CAPABILITY_OPTIONAL_CONTROL_EXCHANGE,
        CAPABILITY_COUNTER_EXILE_FREE_CAST,
    }
)

RETARGET_SINGLE_TARGET_CAPABILITIES: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_RETARGET_SINGLE_TARGET,
            "target.revalidate_resolution",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.event.normalized_target_announcement",
            "trigger.placement.apnap",
        }
    )
)

OPTIONAL_CONTROL_EXCHANGE_CAPABILITIES: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_OPTIONAL_CONTROL_EXCHANGE,
            "continuous.control.fixed_resolution",
            "continuous.control.permanent_exchange",
            "effect.choice.optional_fixed",
            "target.revalidate_resolution",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        }
    )
)

COUNTER_EXILE_FREE_CAST_CAPABILITIES: tuple[str, ...] = tuple(
    sorted(
        {
            CAPABILITY_COUNTER_EXILE_FREE_CAST,
            "casting.lifecycle.fixed_zone_cast",
            "casting.permission.one_shot_exile_without_mana",
            "stack.counter.effect",
            "target.revalidate_resolution",
            "trigger.effect.fixed_event",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
            "zone.change.destination_replacement",
        }
    )
)

_RETARGET_MECHANICS: tuple[str, ...] = (
    RETARGET_SINGLE_TARGET_MECHANIC,
    "cr-115-targets",
)
_CONTROL_EXCHANGE_MECHANICS: tuple[str, ...] = (
    OPTIONAL_CONTROL_EXCHANGE_MECHANIC,
    "fixed-optional-effect-choice",
    "cr-115-targets",
    "cr-611-continuous-effects",
)
_COUNTER_EXILE_MECHANICS: tuple[str, ...] = (
    COUNTER_EXILE_FREE_CAST_MECHANIC,
    "counter",
    "cr-115-targets",
)

_RETARGET_BODY = "change the target of target spell or ability with a single target."
_CONTROL_EXCHANGE_BODY = (
    "you may exchange control of target creature you control "
    "and target creature an opponent controls."
)
_COUNTER_EXILE_BODY = (
    "counter target spell. if that spell is countered this way, exile it instead of "
    "putting it into its owner's graveyard. you may cast that card without paying "
    "its mana cost for as long as it remains exiled."
)
_COUNTER_EXILE_WITH_REMINDER = _COUNTER_EXILE_BODY + " (if it has x in its mana cost, x is 0.)"


def _normalize_body(text: str) -> str:
    return " ".join(text.replace("\u2019", "'").split()).casefold()


def _is_exact_marker_int_one(value: Any) -> bool:
    return type(value) is int and value == 1


def source_turn_up_event_condition() -> dict[str, Any]:
    """Return the canonical source-filtered condition for self turn-face-up triggers."""
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def retarget_single_target_effect() -> dict[str, Any]:
    """Return the closed effect descriptor for single-target stack retargeting."""
    return {
        "op": "retarget_stack_item",
        "stack": "$target.0",
        SOURCE_TURN_UP_RETARGET_FIELD: 1,
    }


def retarget_single_target_schema() -> dict[str, Any]:
    """Reuse the canonical single-announced spell-or-ability stack target schema."""
    return SingleStackTargetChangeSpec(spell_or_ability=True).target_schema


def optional_control_exchange_effect() -> dict[str, Any]:
    """Return the closed effect descriptor for optional own/opponent creature exchange."""
    return {
        "op": "offer_optional_effect",
        "player": "$controller",
        "effects": [
            {
                "op": "exchange_permanent_control",
                "schema_version": 1,
                "left": "$target.0",
                "right": "$target.1",
                SOURCE_TURN_UP_CONTROL_EXCHANGE_FIELD: 1,
            }
        ],
    }


def optional_control_exchange_schema() -> dict[str, Any]:
    """Return the distinct own-creature and opponent-creature target group schema."""
    creature = {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "types_any": ["creature"],
        "count": 1,
    }
    return {
        "groups": [
            {**creature, "id": "own_creature", "controller_relation": "you"},
            {**creature, "id": "opposing_creature", "controller_relation": "opponent"},
        ],
        "globally_distinct": True,
    }


def counter_exile_free_cast_effect() -> dict[str, Any]:
    """Return the closed effect descriptor for counter-to-exile free cast (no lands)."""
    return {
        "op": "counter_stack_target",
        "stack": "$target.0",
        "destination": "exile",
        "allow_land": False,
        SOURCE_TURN_UP_COUNTER_EXILE_FIELD: 1,
    }


def counter_exile_free_cast_schema() -> dict[str, Any]:
    """Reuse the canonical any-spell stack target schema."""
    return fixed_any_spell_target_schema()


def _has_control_exchange_marker(effect: Mapping[str, Any]) -> bool:
    if SOURCE_TURN_UP_CONTROL_EXCHANGE_FIELD in effect:
        return True
    nested = effect.get("effects")
    if isinstance(nested, (list, tuple)):
        return any(
            isinstance(child, Mapping) and SOURCE_TURN_UP_CONTROL_EXCHANGE_FIELD in child
            for child in nested
        )
    return False


def _effect_markers_present(effects: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]]) -> bool:
    for effect in effects:
        if not isinstance(effect, Mapping):
            continue
        if _ALL_MARKERS.intersection(effect) or _has_control_exchange_marker(effect):
            return True
    return False


def validate_source_turn_up_effect(effect: Mapping[str, Any]) -> MorphFlipTriggerKind:
    """Validate one closed source turn-face-up effect descriptor strictly."""
    if not isinstance(effect, Mapping):
        raise ValueError("Source turn-face-up effect must be a mapping")
    raw = thaw_value(effect)
    if SOURCE_TURN_UP_RETARGET_FIELD in raw:
        if (
            not _is_exact_marker_int_one(raw[SOURCE_TURN_UP_RETARGET_FIELD])
            or raw != retarget_single_target_effect()
        ):
            raise ValueError("Source turn-face-up retarget descriptor is malformed")
        return MorphFlipTriggerKind.RETARGET_SINGLE_STACK_ITEM
    if _has_control_exchange_marker(raw):
        expected = optional_control_exchange_effect()
        nested = raw.get("effects")
        if (
            not isinstance(nested, list)
            or len(nested) != 1
            or not isinstance(nested[0], Mapping)
            or not _is_exact_marker_int_one(nested[0].get(SOURCE_TURN_UP_CONTROL_EXCHANGE_FIELD))
            or type(nested[0].get("schema_version")) is not int
            or raw != expected
        ):
            raise ValueError("Source turn-face-up optional control exchange descriptor is malformed")
        return MorphFlipTriggerKind.EXCHANGE_CONTROL_OWN_AND_OPPONENT_CREATURE
    if SOURCE_TURN_UP_COUNTER_EXILE_FIELD in raw:
        if (
            not _is_exact_marker_int_one(raw[SOURCE_TURN_UP_COUNTER_EXILE_FIELD])
            or type(raw.get("allow_land")) is not bool
            or raw != counter_exile_free_cast_effect()
        ):
            raise ValueError("Source turn-face-up counter-exile free-cast descriptor is malformed")
        return MorphFlipTriggerKind.COUNTER_SPELL_EXILE_FREE_CAST
    raise ValueError("Effect is not a source turn-face-up descriptor")


def _expected_contract_for_kind(
    kind: MorphFlipTriggerKind,
) -> tuple[dict[str, Any], tuple[str, ...], tuple[str, ...]]:
    if kind is MorphFlipTriggerKind.RETARGET_SINGLE_STACK_ITEM:
        return (
            retarget_single_target_schema(),
            _RETARGET_MECHANICS,
            RETARGET_SINGLE_TARGET_CAPABILITIES,
        )
    if kind is MorphFlipTriggerKind.EXCHANGE_CONTROL_OWN_AND_OPPONENT_CREATURE:
        return (
            optional_control_exchange_schema(),
            _CONTROL_EXCHANGE_MECHANICS,
            OPTIONAL_CONTROL_EXCHANGE_CAPABILITIES,
        )
    if kind is MorphFlipTriggerKind.COUNTER_SPELL_EXILE_FREE_CAST:
        return (
            counter_exile_free_cast_schema(),
            _COUNTER_EXILE_MECHANICS,
            COUNTER_EXILE_FREE_CAST_CAPABILITIES,
        )
    raise ValueError(f"Unsupported source turn-face-up trigger kind: {kind!r}")


def _is_source_turned_face_up_binding(binding: Any) -> bool:
    event = getattr(binding, "event", None)
    event_value = getattr(event, "value", event)
    return (
        event_value == TURN_FACE_UP_EVENT
        and getattr(binding, "variant", None) == SOURCE_TURNED_FACE_UP_VARIANT
        and getattr(binding, "active_zone", None) == "battlefield"
        and thaw_value(getattr(binding, "event_condition", None)) == source_turn_up_event_condition()
    )


def source_turned_face_up_effect_template(
    binding: Any,
    body: str,
) -> tuple[str, tuple[Mapping[str, Any], ...], Mapping[str, Any], tuple[str, ...]] | None:
    """Match an exact neutral self turn-face-up trigger body to its closed template."""
    if not _is_source_turned_face_up_binding(binding) or not isinstance(body, str):
        return None
    normalized = _normalize_body(body)
    if normalized == _RETARGET_BODY:
        return (
            RETARGET_SINGLE_TARGET_TEMPLATE,
            (retarget_single_target_effect(),),
            retarget_single_target_schema(),
            _RETARGET_MECHANICS,
        )
    if normalized == _CONTROL_EXCHANGE_BODY:
        return (
            OPTIONAL_CONTROL_EXCHANGE_TEMPLATE,
            (optional_control_exchange_effect(),),
            optional_control_exchange_schema(),
            _CONTROL_EXCHANGE_MECHANICS,
        )
    if normalized in (_COUNTER_EXILE_BODY, _COUNTER_EXILE_WITH_REMINDER):
        return (
            COUNTER_EXILE_FREE_CAST_TEMPLATE,
            (counter_exile_free_cast_effect(),),
            counter_exile_free_cast_schema(),
            _COUNTER_EXILE_MECHANICS,
        )
    return None


def source_turned_face_up_node_capabilities(
    *,
    effects: tuple[Mapping[str, Any], ...] | list[Mapping[str, Any]],
    target_schema: Mapping[str, Any] | None,
    mechanic_ids: Any,
    cost_schema: Mapping[str, Any] | None = None,
) -> tuple[str, ...] | None:
    """Return closed capabilities for a self turn-face-up trigger node.

    Returns ``None`` when the node is unrelated to this owner.
    Returns ``()`` (fail closed) when a marker or mechanic is present on a malformed shape.
    """
    mechanics = {str(value).casefold() for value in (mechanic_ids or ())}
    has_marker = _effect_markers_present(effects)
    has_mechanic = bool(_ALL_MECHANICS.intersection(mechanics))
    if not has_marker and not has_mechanic:
        return None
    if cost_schema is not None or len(effects) != 1 or target_schema is None:
        return ()
    try:
        kind = validate_source_turn_up_effect(effects[0])
        expected_schema, required_mechanics, capabilities = _expected_contract_for_kind(kind)
    except (TypeError, ValueError, KeyError):
        return ()
    if not set(required_mechanics).issubset(mechanics):
        return ()
    if stable_json(thaw_value(target_schema)) != stable_json(expected_schema):
        return ()
    return capabilities


def source_turned_face_up_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Recover closed runtime requirements for a self turn-face-up CardProgram."""
    effects = tuple(getattr(program, "effects", ()))
    coverage = tuple(getattr(program, "coverage", ()))
    declared = tuple(getattr(program, "capability_dependencies", ()))
    touches_owner = (
        _effect_markers_present(effects)
        or bool(_ALL_MECHANICS.intersection(coverage))
        or bool(_ALL_CAPABILITIES.intersection(declared))
    )
    if not touches_owner:
        return ()
    if (
        getattr(program, "event", None) != TURN_FACE_UP_EVENT
        or getattr(program, "active_zone", None) != "battlefield"
        or thaw_value(getattr(program, "event_condition", None)) != source_turn_up_event_condition()
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "handlers", ())
        or getattr(program, "trigger_limit", None) is not None
    ):
        raise ValueError(
            "Source turn-face-up trigger requires a battlefield permanent.turned_face_up source subscription"
        )
    required = source_turned_face_up_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=coverage,
        cost_schema=getattr(program, "cost_schema", None),
    )
    if not required:
        raise ValueError("Source turn-face-up trigger descriptor, schema, or mechanics are malformed")
    return required


def binding_kind_for_effect(effect: Mapping[str, Any]) -> MorphFlipTriggerKind | None:
    """Map a validated neutral source turn-face-up effect to its runtime trigger kind."""
    if not isinstance(effect, Mapping) or not _effect_markers_present((effect,)):
        return None
    return validate_source_turn_up_effect(effect)


def validate_source_turn_up_runtime_binding(
    binding: MorphFlipTriggerBinding,
    effect: Mapping[str, Any],
) -> MorphFlipTriggerKind:
    """Verify a runtime ``MorphFlipTriggerBinding`` matches a neutral effect descriptor."""
    kind = validate_source_turn_up_effect(effect)
    if MorphFlipTriggerKind(binding.kind) is not kind:
        raise ValueError(
            f"Runtime trigger binding kind {binding.kind!r} does not match effect kind {kind.value!r}"
        )
    return kind


def source_turned_face_up_trigger_closure(
    *, binding, effects, target_schema, mechanics,
) -> tuple[tuple[str, ...], frozenset[str]]:
    """Return extra capability IDs and trusted mechanics for source_turned_face_up bindings."""
    if binding.variant != SOURCE_TURNED_FACE_UP_VARIANT:
        return (), frozenset()
    from ..rules.alternate_pt_pump import ALTERNATE_PT_PUMP_MECHANIC, alternate_pt_pump_node_capabilities
    from ..rules.opponent_ability_sweep import OPPONENT_ABILITY_SWEEP_MECHANIC, opponent_ability_sweep_node_capabilities

    caps: list[str] = []
    trusted: set[str] = set()
    if tfu_caps := source_turned_face_up_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics, cost_schema=None,
    ):
        caps.extend(tfu_caps)
        trusted.update(m for m in _ALL_MECHANICS if m in mechanics)
    if sweep_caps := opponent_ability_sweep_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    ):
        caps.extend(sweep_caps)
        trusted.update(m for m in mechanics if m in {
            OPPONENT_ABILITY_SWEEP_MECHANIC, "cr-608-resolving-spells-and-abilities", "cr-701-counter",
        })
    if alt_caps := alternate_pt_pump_node_capabilities(
        effects=effects, target_schema=target_schema, mechanic_ids=mechanics,
    ):
        caps.extend(alt_caps)
        trusted.add(ALTERNATE_PT_PUMP_MECHANIC)
    return tuple(caps), frozenset(trusted)


__all__ = [
    "CAPABILITY_COUNTER_EXILE_FREE_CAST",
    "CAPABILITY_OPTIONAL_CONTROL_EXCHANGE",
    "CAPABILITY_RETARGET_SINGLE_TARGET",
    "COUNTER_EXILE_FREE_CAST_CAPABILITIES",
    "COUNTER_EXILE_FREE_CAST_MECHANIC",
    "COUNTER_EXILE_FREE_CAST_TEMPLATE",
    "OPTIONAL_CONTROL_EXCHANGE_CAPABILITIES",
    "OPTIONAL_CONTROL_EXCHANGE_MECHANIC",
    "OPTIONAL_CONTROL_EXCHANGE_TEMPLATE",
    "RETARGET_SINGLE_TARGET_CAPABILITIES",
    "RETARGET_SINGLE_TARGET_MECHANIC",
    "RETARGET_SINGLE_TARGET_TEMPLATE",
    "SOURCE_TURNED_FACE_UP_VARIANT",
    "SOURCE_TURN_UP_CONTROL_EXCHANGE_FIELD",
    "SOURCE_TURN_UP_COUNTER_EXILE_FIELD",
    "SOURCE_TURN_UP_RETARGET_FIELD",
    "TURN_FACE_UP_EVENT",
    "binding_kind_for_effect",
    "counter_exile_free_cast_effect",
    "counter_exile_free_cast_schema",
    "optional_control_exchange_effect",
    "optional_control_exchange_schema",
    "retarget_single_target_effect",
    "retarget_single_target_schema",
    "source_turn_up_event_condition",
    "source_turned_face_up_effect_template",
    "source_turned_face_up_node_capabilities",
    "source_turned_face_up_runtime_dependencies",
    "source_turned_face_up_trigger_closure",
    "validate_source_turn_up_effect",
    "validate_source_turn_up_runtime_binding",
]
