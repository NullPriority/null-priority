"""Neutral runtime and capability helper for upkeep least-power destroy with self-sacrifice.

CR 603.2, 603.8, 608.2c, 608.2d, 701.8, 701.17a, 702.11, 702.12, 702.18:
- "At the beginning of your upkeep, destroy the creature with the least power.
   It can't be regenerated. If two or more creatures are tied for least power,
   you choose one of them."
- "When there are no creatures on the battlefield, sacrifice this enchantment."

Reuses existing trusted destruction, trigger, and public-state trigger owners
with zero new capability entries.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
from ..continuous_conditions import (
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)
from ..destruction import DestructionCause, DestructionResult, destroy_permanent_refs
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_choices.model import SemanticChoiceError
from ..source_maintenance import SourceMaintenanceSpec
from ..state_trigger_model import (
    PublicStateTriggerSpec,
    STATE_TRIGGER_CAPABILITY,
    STATE_TRIGGER_EVENT,
)
from .effect_shape_walkers import contains_nested_key
from .state_triggers import state_trigger_available


FIELD = "upkeep_destroy_least_power_self_sac_version"
VERSION = 1
SPEC_FIELD = "upkeep_destroy_least_power_self_sac"
OPERATION = "upkeep_destroy_least_power_self_sac"
EVENT = "step.begin"
ACTIVE_ZONE = "battlefield"
STATE_EVENT = STATE_TRIGGER_EVENT
MECHANIC = "upkeep-destroy-least-power-self-sac"
TEMPLATE = "upkeep-destroy-least-power-self-sac-v1"
STATE_TEMPLATE = "public-state-source-sacrifice-v1"

CONTROLLER_UPKEEP: dict[str, Any] = {
    "all": [
        {"field": "step", "op": "eq", "value": "upkeep"},
        {"field": "player", "op": "eq", "value": "$source.controller"},
    ]
}

DEPENDENCIES: tuple[str, ...] = (
    "permanent.destroy.effect",
    "permanent.destroy.fixed_set",
    "permanent.destroy.regeneration_prohibition",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

STATE_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted({STATE_TRIGGER_CAPABILITY, *SourceMaintenanceSpec().capabilities})
)

ALL_DEPENDENCIES: tuple[str, ...] = tuple(sorted({*DEPENDENCIES, *STATE_DEPENDENCIES}))

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset(
    {"controller", "regeneration_prohibited", "untargeted", "tie_breaker"}
)
_DEFAULT_PROMPT = (
    "Choose a creature with the least power to destroy (it can't be regenerated)."
)


@dataclass(frozen=True, slots=True)
class UpkeepDestroyLeastPowerSpec:
    """Closed specification for the untargeted least-power upkeep destruction."""

    controller: str = "$controller"
    regeneration_prohibited: bool = True
    untargeted: bool = True
    tie_breaker: str = "controller_choice"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Least-power upkeep destroy controller must be a nonempty string")
        if type(self.regeneration_prohibited) is not bool or not self.regeneration_prohibited:
            raise ValueError("Least-power upkeep destroy requires regeneration prohibition")
        if type(self.untargeted) is not bool or not self.untargeted:
            raise ValueError("Least-power upkeep destroy must be untargeted")
        if self.tie_breaker != "controller_choice":
            raise ValueError("Least-power upkeep destroy requires controller_choice tie-breaking")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "regeneration_prohibited": self.regeneration_prohibited,
            "untargeted": self.untargeted,
            "tie_breaker": self.tie_breaker,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> UpkeepDestroyLeastPowerSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Least-power upkeep destroy spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Least-power upkeep destroy spec has invalid keys")
        return cls(
            controller=data["controller"],
            regeneration_prohibited=data["regeneration_prohibited"],
            untargeted=data["untargeted"],
            tie_breaker=data["tie_breaker"],
        )


@dataclass(frozen=True, slots=True)
class UpkeepDestroyLeastPowerResult:
    """Committed outcome of resolving one least-power upkeep destruction."""

    controller: str
    least_power: int | None
    candidates: tuple[str, ...]
    chosen_ref: str | None
    destroyed_object_ids: tuple[str, ...]
    indestructible_object_ids: tuple[str, ...]
    regenerated_object_ids: tuple[str, ...]
    died_object_ids: tuple[str, ...]
    no_creatures: bool


@dataclass(frozen=True, slots=True)
class PreparedLeastPowerChoice:
    """Public choice context and continuation for tied least-power selection."""

    public_context: dict[str, Any]
    legal_refs: tuple[str, ...]
    auto_selected_ref: str | None
    continuation_effect: dict[str, Any]


@dataclass(frozen=True, slots=True)
class CompletedLeastPowerChoice:
    """Validated controller decision for least-power destruction."""

    actor: str
    selected_ref: str
    effect: dict[str, Any]


def upkeep_destroy_least_power_effect(
    *,
    controller: str = "$controller",
    regeneration_prohibited: bool = True,
    untargeted: bool = True,
    tie_breaker: str = "controller_choice",
) -> dict[str, Any]:
    """Build the closed effect dict for the least-power upkeep destroy ability."""
    spec = UpkeepDestroyLeastPowerSpec(
        controller=controller,
        regeneration_prohibited=regeneration_prohibited,
        untargeted=untargeted,
        tie_breaker=tie_breaker,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def is_upkeep_destroy_least_power_effect(effect: Any) -> bool:
    """Return True when ``effect`` carries this slice's marker field."""
    return isinstance(effect, Mapping) and (
        FIELD in effect or effect.get("op") == OPERATION
    )


def parse_upkeep_destroy_least_power_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> UpkeepDestroyLeastPowerSpec:
    """Validate and decode one closed least-power upkeep destroy effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Least-power upkeep destroy effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Least-power upkeep destroy effect has an invalid shape or version")
    spec = UpkeepDestroyLeastPowerSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Least-power upkeep destroy controller does not match expected controller")
    return spec


def no_creatures_battlefield_condition() -> FixedPublicStateConditionSpec:
    """Return the CR 603.8 condition for zero creatures on the battlefield."""
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST,
        amount=0,
        schema_version=2,
        quantity=CharacteristicQuantitySpec(
            scope=CharacteristicQuantityScope.ALL_ZONES,
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        ),
    )


def no_creatures_state_trigger_spec() -> PublicStateTriggerSpec:
    """Return the closed global-empty public-state trigger spec for creatures."""
    return PublicStateTriggerSpec(
        condition=no_creatures_battlefield_condition(),
        schema_version=2,
    )


def no_creatures_state_trigger_effect() -> dict[str, Any]:
    """Return the canonical source-sacrifice effect for the empty-board state trigger."""
    return SourceMaintenanceSpec().effect()


def upkeep_destroy_least_power_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return reused capability dependencies when effects/schema match this owner."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_upkeep_destroy_least_power_effect(
            effects[0],
            expected_controller="$controller",
        )
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    if (
        getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
    ):
        return False
    condition = getattr(program, "event_condition", None)
    return isinstance(condition, Mapping) and FrozenMap(condition) == FrozenMap(CONTROLLER_UPKEEP)


def upkeep_destroy_least_power_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused runtime capabilities for a matching upkeep program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    coverage = getattr(program, "coverage", ()) or ()
    if MECHANIC not in coverage and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = upkeep_destroy_least_power_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Least-power upkeep destroy requires the exact untargeted controller upkeep trigger"
        )
    return required


def _card_ref(card: Any) -> str:
    ref = getattr(card, "ref", None)
    if type(ref) is str and ref:
        return ref
    return str(getattr(card, "object_id"))


def _is_battlefield_creature(host: Any, card: Any) -> bool:
    if getattr(card, "zone", None) != "battlefield" or getattr(card, "phased_out", False):
        return False
    type_parts = getattr(host, "_effective_type_parts", None)
    if callable(type_parts):
        card_types = type_parts(card)[0]
    else:
        card_types = getattr(card, "types", ())
    return any(str(t).casefold() == "creature" for t in card_types)


def _creature_power(host: Any, card: Any) -> int | None:
    stat_fn = getattr(host, "_numeric_stat", None)
    if callable(stat_fn):
        value = stat_fn(getattr(card, "object_id"), "power")
    else:
        value = getattr(card, "power", None)
    return value if type(value) is int else None


def _is_indestructible(host: Any, card: Any) -> bool:
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        from ..keyword_abilities import normalized_characteristic_keywords

        data = eff_fn(card)
        if isinstance(data, Mapping):
            return "indestructible" in normalized_characteristic_keywords(data)
    keywords = getattr(card, "keywords", ()) or ()
    return any(str(kw).strip().casefold() == "indestructible" for kw in keywords)


def eligible_least_power_creatures(host: Any) -> tuple[int | None, tuple[Any, ...]]:
    """Return ``(least_power, tied_destructible_cards)`` across phased-in battlefield creatures.

    Untargeted selection ignores hexproof, shroud, and protection. Per CR 702.12,
    if any creature tied for least power lacks indestructible, indestructible
    creatures are filtered out; if all creatures tied for least power are
    indestructible, returns ``(least_power, ())``.
    """
    state = host.state
    scored: list[tuple[int, Any]] = []
    for card in state.cards.values():
        if not _is_battlefield_creature(host, card):
            continue
        power = _creature_power(host, card)
        if power is None:
            continue
        scored.append((power, card))
    if not scored:
        return None, ()
    least_power = min(power for power, _ in scored)
    tied = tuple(
        sorted(
            (card for power, card in scored if power == least_power),
            key=lambda c: _card_ref(c),
        )
    )
    destructible = tuple(card for card in tied if not _is_indestructible(host, card))
    if not destructible:
        return least_power, ()
    return least_power, destructible


def choose_least_power_creature_refs(
    host: Any,
    *,
    controller: str,
    chosen_ref: str | None = None,
) -> tuple[int | None, tuple[str, ...], str | None]:
    """Resolve the single creature ref to destroy, enforcing controller choice on ties."""
    if type(controller) is not str or not controller.strip():
        raise ValueError("Controller seat must be a nonempty string")
    least_power, tied_cards = eligible_least_power_creatures(host)
    if not tied_cards:
        if chosen_ref is not None:
            raise ValueError("Cannot choose a creature when no creatures are on the battlefield")
        return None, (), None
    refs = tuple(_card_ref(card) for card in tied_cards)
    ref_by_id = {str(getattr(card, "object_id")): _card_ref(card) for card in tied_cards}
    if len(refs) == 1:
        only_ref = refs[0]
        if chosen_ref is not None and chosen_ref != only_ref and ref_by_id.get(chosen_ref) != only_ref:
            raise ValueError("Chosen creature is not the creature with the least power")
        return least_power, refs, only_ref
    if chosen_ref is None:
        raise ValueError("Controller must choose one creature among those tied for least power")
    if chosen_ref in refs:
        return least_power, refs, chosen_ref
    mapped = ref_by_id.get(chosen_ref)
    if mapped is not None:
        return least_power, refs, mapped
    raise ValueError("Chosen creature is not tied for least power")


def resolve_upkeep_destroy_least_power(
    host: Any,
    *,
    controller: str,
    chosen_ref: str | None = None,
    reason: str = "upkeep_destroy_least_power",
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
) -> UpkeepDestroyLeastPowerResult:
    """Resolve the upkeep trigger via canonical ``destroy_permanent_refs``.

    - Untargeted: hexproof/shroud/protection do not prevent choice or destruction.
    - ``regeneration_prohibited=True``: regeneration shields cannot save it.
    - Indestructible: remains on the battlefield per CR 702.12b.
    """
    least_power, candidates, selected_ref = choose_least_power_creature_refs(
        host,
        controller=controller,
        chosen_ref=chosen_ref,
    )
    if selected_ref is None:
        return UpkeepDestroyLeastPowerResult(
            controller=controller,
            least_power=None,
            candidates=(),
            chosen_ref=None,
            destroyed_object_ids=(),
            indestructible_object_ids=(),
            regenerated_object_ids=(),
            died_object_ids=(),
            no_creatures=True,
        )
    result: DestructionResult = destroy_permanent_refs(
        host,
        (selected_ref,),
        actor=controller,
        reason=reason,
        regeneration_prohibited=True,
        replacement_selections=replacement_selections,
        record_graveyard_outcomes=True,
    )
    return UpkeepDestroyLeastPowerResult(
        controller=controller,
        least_power=least_power,
        candidates=candidates,
        chosen_ref=selected_ref,
        destroyed_object_ids=result.destroyed_object_ids,
        indestructible_object_ids=result.indestructible_object_ids,
        regenerated_object_ids=result.regenerated_object_ids,
        died_object_ids=result.died_object_ids,
        no_creatures=False,
    )


def prepare_upkeep_destroy_least_power_choice(
    effect: Mapping[str, Any],
    ctx: Any,
) -> PreparedLeastPowerChoice:
    """Prepare the public tie-breaking choice from battlefield creatures only."""
    spec = parse_upkeep_destroy_least_power_effect(effect)
    query = ctx.query
    controller = str(getattr(ctx, "controller", spec.controller))
    rows = query.objects(zones=("battlefield",))
    scored: list[tuple[int, str, bool]] = []
    for row in rows:
        if getattr(row, "zone", None) != "battlefield" or getattr(row, "phased_out", False):
            continue
        types = getattr(row, "types", ())
        if not any(str(t).casefold() == "creature" for t in types):
            continue
        power = getattr(row, "power", None)
        if type(power) is not int:
            continue
        keywords = getattr(row, "keywords", ()) or ()
        indestructible = any(str(kw).strip().casefold() == "indestructible" for kw in keywords)
        scored.append((power, str(row.ref), indestructible))
    if not scored:
        return PreparedLeastPowerChoice(
            public_context={
                "controller": controller,
                "least_power": None,
                "legal_refs": (),
                "requires_choice": False,
                "prompt": _DEFAULT_PROMPT,
            },
            legal_refs=(),
            auto_selected_ref=None,
            continuation_effect={
                **thaw_value(effect),
                "controller": controller,
                "legal_refs": [],
                "least_power": None,
            },
        )
    least_power = min(power for power, _, _ in scored)
    legal_refs = tuple(
        sorted(ref for power, ref, ind in scored if power == least_power and not ind)
    )
    auto_ref = legal_refs[0] if len(legal_refs) == 1 else None
    return PreparedLeastPowerChoice(
        public_context={
            "controller": controller,
            "least_power": least_power,
            "legal_refs": legal_refs,
            "requires_choice": len(legal_refs) > 1,
            "prompt": _DEFAULT_PROMPT,
        },
        legal_refs=legal_refs,
        auto_selected_ref=auto_ref,
        continuation_effect={
            **thaw_value(effect),
            "controller": controller,
            "legal_refs": list(legal_refs),
            "least_power": least_power,
        },
    )


def complete_upkeep_destroy_least_power_choice(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> CompletedLeastPowerChoice:
    """Validate the controller's chosen creature ref from tied least-power candidates."""
    del query
    effect = thaw_value(getattr(continuation, "effect", {}))
    controller = effect.get("controller")
    legal_refs = tuple(effect.get("legal_refs", ()))
    actor = response.get("actor")
    if actor != controller:
        raise SemanticChoiceError("Only the trigger's controller may choose among tied creatures")
    objects = tuple(response.get("objects", ()))
    if len(objects) != 1 or objects[0] not in legal_refs:
        raise SemanticChoiceError("Must choose exactly one creature tied for least power")
    return CompletedLeastPowerChoice(
        actor=actor,
        selected_ref=str(objects[0]),
        effect={**effect, "chosen_ref": str(objects[0])},
    )


def should_trigger_no_creatures_sacrifice(
    host: Any,
    source: Any,
    program: Any,
    trigger_batch: Sequence[Any] | None = None,
) -> bool:
    """Return True iff the CR 603.8 empty-battlefield self-sacrifice should trigger now.

    Delegates directly to ``state_triggers.state_trigger_available`` so duplicate
    occurrences already on the stack or pending are suppressed (no infinite loop).
    """
    return state_trigger_available(host, source, program, trigger_batch=trigger_batch)


__all__ = [
    "ACTIVE_ZONE",
    "ALL_DEPENDENCIES",
    "CONTROLLER_UPKEEP",
    "CompletedLeastPowerChoice",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "PreparedLeastPowerChoice",
    "SPEC_FIELD",
    "STATE_DEPENDENCIES",
    "STATE_EVENT",
    "STATE_TEMPLATE",
    "TEMPLATE",
    "UpkeepDestroyLeastPowerResult",
    "UpkeepDestroyLeastPowerSpec",
    "VERSION",
    "choose_least_power_creature_refs",
    "complete_upkeep_destroy_least_power_choice",
    "eligible_least_power_creatures",
    "is_upkeep_destroy_least_power_effect",
    "no_creatures_battlefield_condition",
    "no_creatures_state_trigger_effect",
    "no_creatures_state_trigger_spec",
    "parse_upkeep_destroy_least_power_effect",
    "prepare_upkeep_destroy_least_power_choice",
    "resolve_upkeep_destroy_least_power",
    "should_trigger_no_creatures_sacrifice",
    "upkeep_destroy_least_power_effect",
    "upkeep_destroy_least_power_node_capabilities",
    "upkeep_destroy_least_power_program_dependencies",
]
