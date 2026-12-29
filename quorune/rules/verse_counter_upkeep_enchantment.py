"""Neutral runtime and capability helper for upkeep verse-counter sacrifice enchantments.

CR 113.7a, 118.3, 400.7, 602.2a, 602.2b, 603.2, 603.5, 608.2h, 615.1, 615.7, 701.8, 701.9a, 701.17a, 701.21a.
Covers the five verse-counter sacrifice enchantment modes through one closed owner:
``prevent_divided_damage``, ``destroy_nonblack_no_regen``, ``look_hand_discard_up_to``,
``destroy_artifacts_or_enchantments``, and ``destroy_lands``.
Reuses existing trusted capability owners with zero new capability entries.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..replacement.immutable import FrozenMap, thaw_value
from .condition_schema_common import controller_step_condition
from .effect_shape_walkers import contains_nested_key

if TYPE_CHECKING:
    from ..damage_modifier_state import DamagePreventionShield, DamageSubject

UPKEEP_FIELD = "verse_counter_upkeep_version"
ACTIVATED_FIELD = "verse_counter_sacrifice_version"
VERSION = 1
SPEC_FIELD = "verse_counter_sacrifice_spec"
UPKEEP_SPEC_FIELD = "verse_counter_upkeep_spec"
LKI_CONTEXT_KEY = "verse_counter_sacrifice_lki_v1"
BOUND_LKI_FIELD = "_lki_verse_receipt"

UPKEEP_OPERATION = "verse_counter_upkeep_may_put"
ACTIVATED_OPERATION = "verse_counter_sacrifice_resolve"

EVENT = "step.begin"
ACTIVE_ZONE = "battlefield"
COUNTER_KIND = "verse"
CONTROLLER_TOKEN = "$source.controller"

UPKEEP_MECHANIC = "verse-counter-upkeep-may-put"
UPKEEP_TEMPLATE = "verse-counter-upkeep-may-put-v1"

MODE_PREVENT_DIVIDED_DAMAGE = "prevent_divided_damage"
MODE_DESTROY_NONBLACK_NO_REGEN = "destroy_nonblack_no_regen"
MODE_LOOK_HAND_DISCARD_UP_TO = "look_hand_discard_up_to"
MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS = "destroy_artifacts_or_enchantments"
MODE_DESTROY_LANDS = "destroy_lands"

_MODE_MANA_COSTS: dict[str, str] = {
    MODE_PREVENT_DIVIDED_DAMAGE: "",
    MODE_DESTROY_NONBLACK_NO_REGEN: "{1}{B}",
    MODE_LOOK_HAND_DISCARD_UP_TO: "{B}",
    MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS: "{W}",
    MODE_DESTROY_LANDS: "{R}",
}
VALID_MODES: frozenset[str] = frozenset(_MODE_MANA_COSTS)

MODE_TEMPLATES: dict[str, str] = {
    MODE_PREVENT_DIVIDED_DAMAGE: "verse-counter-sac-prevent-divided-damage-v1",
    MODE_DESTROY_NONBLACK_NO_REGEN: "verse-counter-sac-destroy-nonblack-no-regen-v1",
    MODE_LOOK_HAND_DISCARD_UP_TO: "verse-counter-sac-look-hand-discard-up-to-v1",
    MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS: "verse-counter-sac-destroy-artifacts-or-enchantments-v1",
    MODE_DESTROY_LANDS: "verse-counter-sac-destroy-lands-v1",
}
MODE_MECHANICS: dict[str, str] = {m: t.removesuffix("-v1") for m, t in MODE_TEMPLATES.items()}

# Canonical controller-upkeep condition (`player == $source.controller`), matching engine step.begin payload.
CONTROLLER_UPKEEP: dict[str, Any] = controller_step_condition("upkeep")

UPKEEP_DEPENDENCIES: tuple[str, ...] = (
    "counter.producer.fixed_effect", "trigger.effect.fixed_event", "trigger.placement.apnap",
)
_DESTROY_BASE_DEPS: tuple[str, ...] = (
    "cost.sacrifice.fixed_source_resolution", "permanent.destroy.effect",
    "permanent.destroy.fixed_set", "zone.change.destination_replacement",
)
MODE_DEPENDENCIES: dict[str, tuple[str, ...]] = {
    MODE_PREVENT_DIVIDED_DAMAGE: (
        "cost.sacrifice.fixed_source_resolution", "damage.prevention.order", "damage.prevention.persistent_amount",
    ),
    MODE_DESTROY_NONBLACK_NO_REGEN: (
        "cost.sacrifice.fixed_source_resolution", "permanent.destroy.effect", "permanent.destroy.fixed_set",
        "permanent.destroy.regeneration_prohibition", "zone.change.destination_replacement",
    ),
    MODE_LOOK_HAND_DISCARD_UP_TO: (
        "choice.target_hand.selected_reveal_discard", "cost.sacrifice.fixed_source_resolution",
    ),
    MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS: _DESTROY_BASE_DEPS,
    MODE_DESTROY_LANDS: _DESTROY_BASE_DEPS,
}
ALL_DEPENDENCIES: tuple[str, ...] = tuple(
    sorted({*UPKEEP_DEPENDENCIES, *(dep for deps in MODE_DEPENDENCIES.values() for dep in deps)})
)

_DESTROY_MODE_RULES: dict[str, tuple[frozenset[str], bool, bool, str]] = {
    MODE_DESTROY_NONBLACK_NO_REGEN: (frozenset({"creature"}), True, True, "nonblack creature"),
    MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS: (frozenset({"artifact", "enchantment"}), False, False, "artifact or enchantment"),
    MODE_DESTROY_LANDS: (frozenset({"land"}), False, False, "land"),
}
_ALLOWED_UPKEEP_EFFECT_KEYS = frozenset({"op", UPKEEP_FIELD, UPKEEP_SPEC_FIELD})
_ALLOWED_UPKEEP_SPEC_KEYS = frozenset({"controller", "counter_kind", "optional", "amount"})
_ALLOWED_ACTIVATED_EFFECT_KEYS = frozenset({"op", ACTIVATED_FIELD, SPEC_FIELD})
_ALLOWED_ACTIVATED_SPEC_KEYS = frozenset({"mode", "counter_kind", "mana_cost", "requires_sacrifice"})
_REQUIRED_LKI_KEYS = frozenset(
    {"source_ref", "source_object_id", "source_identity", "semantic_key", "verse_count", "controller"}
)


def _expected_mana_cost(mode: str) -> str:
    if mode not in _MODE_MANA_COSTS:
        raise ValueError(f"Unsupported verse counter sacrifice mode: {mode!r}")
    return _MODE_MANA_COSTS[mode]


@dataclass(frozen=True, slots=True)
class VerseCounterUpkeepSpec:
    controller: str = CONTROLLER_TOKEN
    counter_kind: str = COUNTER_KIND
    optional: bool = True
    amount: int = 1

    def __post_init__(self) -> None:
        if self.controller != CONTROLLER_TOKEN:
            raise ValueError(f"Upkeep counter controller must be {CONTROLLER_TOKEN!r}")
        if self.counter_kind != COUNTER_KIND:
            raise ValueError("Upkeep counter kind must be 'verse'")
        if type(self.optional) is not bool or not self.optional:
            raise ValueError("Upkeep counter placement must be optional")
        if type(self.amount) is not int or self.amount != 1:
            raise ValueError("Upkeep counter placement amount must be 1")

    def to_dict(self) -> dict[str, Any]:
        return {"controller": self.controller, "counter_kind": self.counter_kind,
                "optional": self.optional, "amount": self.amount}

    @classmethod
    def from_dict(cls, raw: Any) -> VerseCounterUpkeepSpec:
        data = thaw_value(raw) if isinstance(raw, Mapping) else None
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_UPKEEP_SPEC_KEYS:
            raise ValueError("Upkeep counter spec has invalid keys")
        return cls(controller=data["controller"], counter_kind=data["counter_kind"],
                   optional=data["optional"], amount=data["amount"])


@dataclass(frozen=True, slots=True)
class VerseCounterSacrificeSpec:
    mode: str
    counter_kind: str = COUNTER_KIND
    mana_cost: str = ""
    requires_sacrifice: bool = True

    def __post_init__(self) -> None:
        expected_mana = _expected_mana_cost(self.mode)
        if self.counter_kind != COUNTER_KIND:
            raise ValueError("Sacrifice counter kind must be 'verse'")
        if type(self.mana_cost) is not str or self.mana_cost != expected_mana:
            raise ValueError(f"Mode {self.mode!r} requires mana cost {expected_mana!r}, got {self.mana_cost!r}")
        if type(self.requires_sacrifice) is not bool or not self.requires_sacrifice:
            raise ValueError("Activation requires sacrificing this enchantment")

    def to_dict(self) -> dict[str, Any]:
        return {"mode": self.mode, "counter_kind": self.counter_kind,
                "mana_cost": self.mana_cost, "requires_sacrifice": self.requires_sacrifice}

    @classmethod
    def from_dict(cls, raw: Any) -> VerseCounterSacrificeSpec:
        data = thaw_value(raw) if isinstance(raw, Mapping) else None
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_ACTIVATED_SPEC_KEYS:
            raise ValueError("Verse counter sacrifice spec has invalid keys")
        return cls(mode=data["mode"], counter_kind=data["counter_kind"],
                   mana_cost=data["mana_cost"], requires_sacrifice=data["requires_sacrifice"])


@dataclass(frozen=True, slots=True)
class VerseUpkeepResolutionResult:
    controller: str; source_id: str; accepted: bool; previous_count: int; new_count: int; added: int


@dataclass(frozen=True, slots=True)
class VersePreventionPlanResult:
    controller: str; source_id: str; lki_verse_count: int; total_allocated: int
    shields: tuple[DamagePreventionShield, ...]


@dataclass(frozen=True, slots=True)
class VerseDestroyResult:
    controller: str; source_id: str; mode: str; lki_verse_count: int
    targeted_refs: tuple[str, ...]; destroyed_object_ids: tuple[str, ...]
    indestructible_object_ids: tuple[str, ...]; regenerated_object_ids: tuple[str, ...]
    died_object_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class VerseHandDiscardPreparation:
    controller: str; opponent: str; source_id: str; lki_verse_count: int
    visible_refs: tuple[str, ...]; public_context: dict[str, Any]


@dataclass(frozen=True, slots=True)
class VerseHandDiscardResult:
    controller: str; opponent: str; source_id: str; lki_verse_count: int; discarded_refs: tuple[str, ...]


def verse_counter_upkeep_effect(
    *, controller: str = CONTROLLER_TOKEN, counter_kind: str = COUNTER_KIND,
    optional: bool = True, amount: int = 1,
) -> dict[str, Any]:
    spec = VerseCounterUpkeepSpec(controller=controller, counter_kind=counter_kind, optional=optional, amount=amount)
    return {"op": UPKEEP_OPERATION, UPKEEP_FIELD: VERSION, UPKEEP_SPEC_FIELD: spec.to_dict()}


def verse_counter_sacrifice_effect(
    mode: str, *, counter_kind: str = COUNTER_KIND, mana_cost: str | None = None,
    requires_sacrifice: bool = True,
) -> dict[str, Any]:
    resolved_mana = _expected_mana_cost(mode) if mana_cost is None else mana_cost
    spec = VerseCounterSacrificeSpec(
        mode=mode, counter_kind=counter_kind, mana_cost=resolved_mana, requires_sacrifice=requires_sacrifice,
    )
    return {"op": ACTIVATED_OPERATION, ACTIVATED_FIELD: VERSION, SPEC_FIELD: spec.to_dict()}


def parse_verse_counter_upkeep_effect(effect: Any, *, expected_controller: str | None = CONTROLLER_TOKEN) -> VerseCounterUpkeepSpec:
    raw = thaw_value(effect) if isinstance(effect, Mapping) else None
    if (not isinstance(raw, Mapping) or set(raw) != _ALLOWED_UPKEEP_EFFECT_KEYS
            or raw.get("op") != UPKEEP_OPERATION or type(raw.get(UPKEEP_FIELD)) is not int
            or raw.get(UPKEEP_FIELD) != VERSION):
        raise ValueError("Upkeep verse counter effect has invalid shape or version")
    spec = VerseCounterUpkeepSpec.from_dict(raw[UPKEEP_SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Upkeep verse counter controller mismatch")
    return spec


def parse_verse_counter_sacrifice_effect(effect: Any) -> VerseCounterSacrificeSpec:
    raw = thaw_value(effect) if isinstance(effect, Mapping) else None
    if (not isinstance(raw, Mapping) or set(raw) != _ALLOWED_ACTIVATED_EFFECT_KEYS
            or raw.get("op") != ACTIVATED_OPERATION or type(raw.get(ACTIVATED_FIELD)) is not int
            or raw.get(ACTIVATED_FIELD) != VERSION):
        raise ValueError("Verse counter sacrifice effect has invalid shape or version")
    return VerseCounterSacrificeSpec.from_dict(raw[SPEC_FIELD])


def verse_counter_upkeep_node_capabilities(effects: Any, target_schema: Any) -> tuple[str, ...]:
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_verse_counter_upkeep_effect(effects[0], expected_controller=CONTROLLER_TOKEN)
    except (TypeError, ValueError, KeyError):
        return ()
    return UPKEEP_DEPENDENCIES


def verse_counter_sacrifice_node_capabilities(effects: Any) -> tuple[str, ...]:
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        return MODE_DEPENDENCIES[parse_verse_counter_sacrifice_effect(effects[0]).mode]
    except (TypeError, ValueError, KeyError):
        return ()


def verse_counter_upkeep_program_dependencies(program: Any) -> tuple[str, ...]:
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    coverage = getattr(program, "coverage", ()) or ()
    if UPKEEP_MECHANIC not in coverage and not contains_nested_key((effects, handlers), UPKEEP_FIELD):
        return ()
    required = verse_counter_upkeep_node_capabilities(effects, getattr(program, "target_schema", None))
    condition = getattr(program, "event_condition", None)
    if (not required or getattr(program, "event", None) != EVENT
            or getattr(program, "active_zone", None) != ACTIVE_ZONE
            or getattr(program, "cost_schema", None) is not None
            or getattr(program, "trigger_limit", None) is not None
            or not isinstance(condition, Mapping) or FrozenMap(condition) != FrozenMap(CONTROLLER_UPKEEP)):
        raise ValueError("Verse counter upkeep trigger requires the exact controller upkeep shape")
    return required


def verse_counter_sacrifice_program_dependencies(program: Any) -> tuple[str, ...]:
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    coverage = getattr(program, "coverage", ()) or ()
    if (not any(m in coverage for m in MODE_MECHANICS.values())
            and not contains_nested_key((effects, handlers), ACTIVATED_FIELD)):
        return ()
    required = verse_counter_sacrifice_node_capabilities(effects)
    if not required or getattr(program, "active_zone", None) != ACTIVE_ZONE:
        raise ValueError("Verse counter sacrifice activation requires battlefield active zone and valid effect")
    return required


def is_closed_verse_counter_sacrifice_program(program: Any) -> bool:
    """Return True when a verse-counter sacrifice program satisfies its exact closed deps."""
    try:
        required = verse_counter_sacrifice_program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    if not required:
        return False
    declared = set(getattr(program, "capability_dependencies", ()) or ())
    return set(required).issubset(declared)


def verse_counter_count(counters: Mapping[str, int] | None) -> int:
    if counters is None:
        return 0
    if not isinstance(counters, Mapping):
        raise ValueError("Counters snapshot must be a mapping")
    raw = counters.get(COUNTER_KIND, 0)
    if type(raw) is not int or raw < 0:
        raise ValueError("Verse counter count must be a non-negative integer")
    return raw


def capture_sacrificed_source_verse_lki(host: Any, program: Any, source: Any) -> dict[str, Any]:
    """Capture last-known verse counters from the live source right before sacrifice cost runs."""
    if program is None or not verse_counter_sacrifice_program_dependencies(program):
        return {}
    if (host.state.cards.get(getattr(source, "object_id", None)) is not source
            or getattr(source, "zone", None) != ACTIVE_ZONE or getattr(source, "phased_out", False)):
        raise ValueError("Sacrifice source changed before verse counter LKI capture")
    counters = getattr(source, "counters", None)
    return {LKI_CONTEXT_KEY: {
        "source_ref": str(source.ref),
        "source_object_id": str(source.object_id),
        "source_identity": str(source.logical_object_id),
        "semantic_key": str(program.key),
        "verse_count": verse_counter_count(counters if isinstance(counters, Mapping) else {}),
        "controller": str(source.controller),
    }}


def read_lki_verse_count_from_context(
    context: Any, *, expected_source_ref: str | None = None,
    expected_source_identity: str | None = None, expected_semantic_key: str | None = None,
) -> int:
    """Read and verify the captured LKI verse count from activation stack-item context."""
    if not isinstance(context, Mapping):
        raise ValueError("Missing activation context for verse counter LKI")
    receipt = context.get(LKI_CONTEXT_KEY)
    if not isinstance(receipt, Mapping) or set(receipt) != _REQUIRED_LKI_KEYS:
        raise ValueError("Missing or malformed verse counter LKI receipt")
    count = receipt["verse_count"]
    if type(count) is not int or count < 0:
        raise ValueError("LKI verse count must be a non-negative integer")
    if expected_source_ref is not None and receipt["source_ref"] != expected_source_ref:
        raise ValueError("Verse counter LKI source ref mismatch")
    if expected_source_identity is not None and receipt["source_identity"] != expected_source_identity:
        raise ValueError("Verse counter LKI source incarnation mismatch")
    if expected_semantic_key is not None and receipt["semantic_key"] != expected_semantic_key:
        raise ValueError("Verse counter LKI semantic key mismatch")
    return count


def bind_verse_counter_target_schema(
    source: Any, program: Any, schema: Mapping[str, Any] | None,
) -> Mapping[str, Any] | None:
    """Bind ``up_to`` X targets to the live source permanent's verse counter count."""
    if not isinstance(schema, Mapping) or "count_parameter" not in schema or program is None:
        return schema
    if not verse_counter_sacrifice_program_dependencies(program):
        return schema
    from ..target_cardinality import bind_announced_target_schema

    counters = getattr(source, "counters", None)
    count = verse_counter_count(counters if isinstance(counters, Mapping) else {})
    return bind_announced_target_schema(schema, count)


def bind_verse_counter_sacrifice(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any]:
    """Bind a resolving sacrifice ability to its real captured LKI receipt on ``item.context``."""
    if "lki_verse_count" in raw_effect or BOUND_LKI_FIELD in raw_effect:
        raise ValueError("Synthetic lki_verse_count override is forbidden")
    spec = parse_verse_counter_sacrifice_effect(raw_effect)
    context = getattr(item, "context", None)
    expected_identity = (
        context.get("source_logical_object_id")
        if isinstance(context, Mapping) and "source_logical_object_id" in context
        else getattr(item, "source_logical_object_id", None)
    )
    count = read_lki_verse_count_from_context(
        context,
        expected_source_ref=getattr(item, "source_ref", None),
        expected_source_identity=expected_identity,
        expected_semantic_key=getattr(item, "semantic_key", None),
    )
    program = host.semantics.get(getattr(item, "semantic_key", None)) if hasattr(host, "semantics") else None
    if program is not None and not verse_counter_sacrifice_program_dependencies(program):
        raise ValueError("Activation program is not a valid verse counter sacrifice ability")
    bound = {
        "op": ACTIVATED_OPERATION,
        ACTIVATED_FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
        BOUND_LKI_FIELD: {**dict(context[LKI_CONTEXT_KEY]), "verse_count": count},
    }
    targets = tuple(
        ref for ref in (getattr(item, "targets", ()) or ())
        if isinstance(ref, str) and ref
    )
    if spec.mode in _DESTROY_MODE_RULES:
        bound["target_refs"] = list(targets)
    elif spec.mode == MODE_LOOK_HAND_DISCARD_UP_TO and len(targets) == 1:
        bound["opponent"] = targets[0]
    elif spec.mode == MODE_PREVENT_DIVIDED_DAMAGE:
        raw_allocs = context.get("verse_prevention_allocations") if isinstance(context, Mapping) else None
        if raw_allocs is not None:
            bound["allocations"] = raw_allocs
    return bound


def resolve_verse_counter_upkeep(card: Any, *, controller: str, accept: bool, prohibited: bool = False) -> VerseUpkeepResolutionResult:
    if type(controller) is not str or not controller.strip():
        raise ValueError("Controller seat must be a nonempty string")
    if type(accept) is not bool:
        raise ValueError("Optional counter decision must be a boolean")
    source_id = str(getattr(card, "object_id"))
    counters = getattr(card, "counters", None)
    if not isinstance(counters, dict):
        raise ValueError("Source permanent counters must be a mutable dict")
    prev = verse_counter_count(counters)
    if not accept or prohibited:
        return VerseUpkeepResolutionResult(controller, source_id, False, prev, prev, 0)
    counters[COUNTER_KIND] = prev + 1
    return VerseUpkeepResolutionResult(controller, source_id, True, prev, prev + 1, 1)


def deserialize_prevention_allocations(
    raw_allocations: Any,
) -> tuple[tuple[DamageSubject, int], ...]:
    """Normalize serialized or typed divided-prevention allocation entries."""
    from ..damage_modifier_state import DamageSubject

    if raw_allocations is None:
        return ()
    if not isinstance(raw_allocations, (list, tuple)):
        raise ValueError("Divided prevention allocations must be a sequence")
    parsed: list[tuple[DamageSubject, int]] = []
    for entry in raw_allocations:
        if isinstance(entry, (list, tuple)) and len(entry) == 2:
            raw_subject, amount = entry
        elif isinstance(entry, Mapping) and set(entry) == {"subject", "amount"}:
            raw_subject, amount = entry["subject"], entry["amount"]
        else:
            raise ValueError("Malformed divided prevention allocation entry")
        subject = (
            raw_subject
            if isinstance(raw_subject, DamageSubject)
            else DamageSubject.from_dict(thaw_value(raw_subject))
            if isinstance(raw_subject, Mapping)
            else None
        )
        if subject is None:
            raise ValueError("Prevention target must be a DamageSubject")
        parsed.append((subject, amount))
    return tuple(parsed)


def plan_divided_damage_prevention_shields(
    *, controller: str, source_id: str, lki_verse_count: int,
    allocations: Sequence[tuple[DamageSubject, int]], turn_sequence: int,
    shield_id_prefix: str = "verse-prevent",
) -> VersePreventionPlanResult:
    """Build CR 615.1 / 615.7 divided AMOUNT prevention shields up to LKI verse count."""
    from ..damage_modifier_state import (
        DamageModifierDuration, DamagePreventionShield, DamageSubject,
        PreventionDamageKind, PreventionMode, PreventionRecipientKind,
    )
    if type(controller) is not str or not controller.strip():
        raise ValueError("Controller seat must be a nonempty string")
    if type(source_id) is not str or not source_id.strip():
        raise ValueError("Source ID must be a nonempty string")
    if type(lki_verse_count) is not int or lki_verse_count < 0:
        raise ValueError("LKI verse count must be a non-negative integer")
    if type(turn_sequence) is not int or turn_sequence < 0:
        raise ValueError("Turn sequence must be a non-negative integer")
    seen_subjects: set[tuple[str, str]] = set()
    total = 0
    shields: list[DamagePreventionShield] = []
    for index, (subject, amount) in enumerate(allocations):
        if not isinstance(subject, DamageSubject):
            raise ValueError("Prevention target must be a DamageSubject")
        key = (subject.kind, subject.ref)
        if key in seen_subjects:
            raise ValueError("Duplicate prevention target in divided allocation")
        seen_subjects.add(key)
        if type(amount) is not int or amount < 1:
            raise ValueError("Each prevention target allocation must be a positive integer")
        total += amount
        if total > lki_verse_count:
            raise ValueError("Divided prevention total exceeds last-known verse counter count")
        shields.append(DamagePreventionShield(
            shield_id=f"{shield_id_prefix}:{source_id}:{index}", source_id=source_id,
            controller=controller, subject=subject, mode=PreventionMode.AMOUNT, remaining=amount,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN, created_turn_sequence=turn_sequence,
            damage_kind=PreventionDamageKind.ANY, recipient_kind=PreventionRecipientKind.ANY,
        ))
    return VersePreventionPlanResult(controller, source_id, lki_verse_count, total, tuple(shields))


def commit_divided_damage_prevention_shields(host: Any, plan: VersePreventionPlanResult) -> tuple[DamagePreventionShield, ...]:
    for shield in plan.shields:
        subject = shield.subject
        if subject.kind == "player":
            if subject.ref not in host.state.players:
                raise ValueError(f"Prevention target player not found: {subject.ref!r}")
        else:
            card = _lookup_card(host, subject.ref)
            if (card is None or getattr(card, "zone", None) != ACTIVE_ZONE
                    or getattr(card, "phased_out", False)
                    or card.object_id != subject.object_id
                    or card.logical_object_id != subject.logical_object_id
                    or card.owner != subject.owner):
                raise ValueError(f"Prevention target permanent changed identity: {subject.ref!r}")
    host.state.damage_prevention_shields.extend(plan.shields)
    return plan.shields


def _is_black_card(card: Any, host: Any = None) -> bool:
    colors = (host._effective_card_data(card).get("colors", ()) or ()
              if host is not None and callable(getattr(host, "_effective_card_data", None))
              else getattr(card, "colors", ()) or ())
    return any(str(color).casefold() in {"b", "black"} for color in colors)


def _lookup_card(host: Any, target: str) -> Any | None:
    card = host.state.cards.get(target)
    return card if card is not None else next((c for c in host.state.cards.values() if getattr(c, "ref", None) == target), None)


def _card_types(host: Any, card: Any) -> frozenset[str]:
    type_parts = getattr(host, "_effective_type_parts", None)
    raw = type_parts(card)[0] if callable(type_parts) else getattr(card, "types", ())
    return frozenset(str(t).casefold() for t in raw)


def resolve_destroy_up_to_x(
    host: Any, *, mode: str, controller: str, source_id: str, lki_verse_count: int,
    target_refs: Sequence[str], reason: str | None = None,
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
) -> VerseDestroyResult:
    """Validate and destroy up to X legal targets for any verse-counter destroy mode."""
    if mode not in _DESTROY_MODE_RULES:
        raise ValueError(f"Mode {mode!r} is not a destroy mode")
    if type(controller) is not str or not controller.strip():
        raise ValueError("Controller seat must be a nonempty string")
    if type(lki_verse_count) is not int or lki_verse_count < 0:
        raise ValueError("LKI verse count must be a non-negative integer")
    refs = tuple(str(ref) for ref in target_refs)
    if len(set(refs)) != len(refs):
        raise ValueError("Duplicate target permanent in destruction list")
    if len(refs) > lki_verse_count:
        raise ValueError("Number of targets exceeds last-known verse counter count")

    allowed_types, reject_black, no_regen, label = _DESTROY_MODE_RULES[mode]
    resolved_cards: list[Any] = []
    for ref in refs:
        card = _lookup_card(host, ref)
        if card is None:
            raise ValueError(f"Target permanent not found: {ref!r}")
        if getattr(card, "zone", None) != ACTIVE_ZONE or getattr(card, "phased_out", False):
            raise ValueError(f"Target is not a phased-in battlefield permanent: {ref!r}")
        if not (_card_types(host, card) & allowed_types):
            raise ValueError(f"Target must be a {label}: {ref!r}")
        if reject_black and _is_black_card(card, host):
            raise ValueError(f"Target creature must be nonblack: {ref!r}")
        resolved_cards.append(card)
    if not resolved_cards:
        return VerseDestroyResult(controller, source_id, mode, lki_verse_count, (), (), (), (), ())

    from ..destruction import DestructionResult, destroy_permanent_refs

    result: DestructionResult = destroy_permanent_refs(
        host, tuple(getattr(c, "ref", c.object_id) for c in resolved_cards),
        actor=controller, reason=reason or f"verse_counter_{mode}",
        regeneration_prohibited=no_regen, replacement_selections=replacement_selections,
        record_graveyard_outcomes=True,
    )
    return VerseDestroyResult(
        controller, source_id, mode, lki_verse_count, refs,
        result.destroyed_object_ids, result.indestructible_object_ids,
        result.regenerated_object_ids, result.died_object_ids,
    )


def prepare_look_opponent_hand_discard(
    host: Any, *, controller: str, opponent: str, source_id: str, lki_verse_count: int,
) -> VerseHandDiscardPreparation:
    if type(controller) is not str or not controller.strip():
        raise ValueError("Controller seat must be a nonempty string")
    if type(opponent) is not str or not opponent.strip() or opponent == controller:
        raise ValueError("Target must be an opponent, not the controller")
    if type(lki_verse_count) is not int or lki_verse_count < 0:
        raise ValueError("LKI verse count must be a non-negative integer")
    visible_refs = tuple(sorted(
        str(getattr(card, "object_id"))
        for card in host.state.cards.values()
        if getattr(card, "zone", None) == "hand"
        and getattr(card, "owner", getattr(card, "controller", None)) == opponent
    ))
    public_context = {"controller": controller, "opponent": opponent, "source_id": source_id,
                      "max_discard": lki_verse_count, "hand_size": len(visible_refs)}
    return VerseHandDiscardPreparation(controller, opponent, source_id, lki_verse_count, visible_refs, public_context)


def project_hand_discard_view(preparation: VerseHandDiscardPreparation, *, viewer: str) -> dict[str, Any]:
    """Viewer-scoped hand-inspection view enforcing private-info redaction (CR 400.2 / 701.17a)."""
    if viewer == preparation.controller or viewer == preparation.opponent:
        return {**preparation.public_context, "visible_refs": list(preparation.visible_refs)}
    return {**preparation.public_context, "visible_refs": None}


def complete_look_opponent_hand_discard(
    host: Any, preparation: VerseHandDiscardPreparation, *, actor: str, chosen_refs: Sequence[str],
) -> VerseHandDiscardResult:
    from ..semantic_choices.model import SemanticChoiceError

    if actor != preparation.controller:
        raise SemanticChoiceError("Only the ability's controller may choose cards to discard")
    chosen = tuple(str(ref) for ref in chosen_refs)
    if len(set(chosen)) != len(chosen):
        raise SemanticChoiceError("Duplicate card selected for discard")
    if len(chosen) > preparation.lki_verse_count:
        raise SemanticChoiceError("Chosen card count exceeds last-known verse counter count")
    visible_set = set(preparation.visible_refs)
    cards_to_move = []
    for ref in chosen:
        if ref not in visible_set:
            raise SemanticChoiceError("Chosen card is not in target opponent's hand")
        card = host.state.cards.get(ref)
        if card is None or getattr(card, "zone", None) != "hand":
            raise SemanticChoiceError("Chosen card left target opponent's hand")
        cards_to_move.append(card)
    if hasattr(host, "move_card"):
        from ..zone_transitions import ZoneTransitionOwner

        zone_owner = ZoneTransitionOwner(host)
        for card in cards_to_move:
            zone_owner.move_card(card.object_id, "graveyard", reason="verse_counter_discard")
    else:
        for card in cards_to_move:
            card.zone = "graveyard"
    return VerseHandDiscardResult(
        preparation.controller, preparation.opponent, preparation.source_id,
        preparation.lki_verse_count, chosen,
    )


def execute_verse_counter_upkeep(
    host: Any, effect: Mapping[str, Any], *, actor: str, operation: str, reason: str,
) -> VerseUpkeepResolutionResult:
    if operation != UPKEEP_OPERATION:
        raise ValueError(f"Unsupported upkeep operation: {operation!r}")
    parse_verse_counter_upkeep_effect(
        {k: v for k, v in effect.items() if k in _ALLOWED_UPKEEP_EFFECT_KEYS},
        expected_controller=CONTROLLER_TOKEN,
    )
    source_id = effect.get("source_object_id") or (effect.get("_runtime_source") or {}).get("object_id")
    source = host.state.cards.get(source_id) if source_id else None
    if source is None or getattr(source, "zone", None) != ACTIVE_ZONE:
        raise ValueError("Source enchantment is no longer on the battlefield")
    return resolve_verse_counter_upkeep(source, controller=actor, accept=bool(effect.get("accept", True)))


def execute_verse_counter_sacrifice(
    host: Any, effect: Mapping[str, Any], *, actor: str, operation: str, reason: str,
) -> Any:
    """Domain dispatch entrypoint requiring a verified LKI receipt from sacrifice cost commit."""
    if operation != ACTIVATED_OPERATION:
        raise ValueError(f"Unsupported sacrifice operation: {operation!r}")
    if "lki_verse_count" in effect:
        raise ValueError("Synthetic lki_verse_count is forbidden in runtime dispatch")
    spec = parse_verse_counter_sacrifice_effect({k: v for k, v in effect.items() if k in _ALLOWED_ACTIVATED_EFFECT_KEYS})
    receipt = effect.get(BOUND_LKI_FIELD)
    context = {LKI_CONTEXT_KEY: receipt} if isinstance(receipt, Mapping) else effect.get("_context")
    lki_count = read_lki_verse_count_from_context(context)
    source_id = str(context[LKI_CONTEXT_KEY]["source_object_id"])
    if spec.mode == MODE_PREVENT_DIVIDED_DAMAGE:
        plan = plan_divided_damage_prevention_shields(
            controller=actor, source_id=source_id, lki_verse_count=lki_count,
            allocations=deserialize_prevention_allocations(effect.get("allocations", ())),
            turn_sequence=host.state.turn_sequence,
        )
        commit_divided_damage_prevention_shields(host, plan)
        return plan
    if spec.mode in _DESTROY_MODE_RULES:
        return resolve_destroy_up_to_x(
            host, mode=spec.mode, controller=actor, source_id=source_id, lki_verse_count=lki_count,
            target_refs=effect.get("target_refs", ()), reason=reason,
            replacement_selections=effect.get("replacement_selections", ()),
        )
    prep = prepare_look_opponent_hand_discard(
        host, controller=actor, opponent=effect.get("opponent"), source_id=source_id, lki_verse_count=lki_count,
    )
    return (complete_look_opponent_hand_discard(host, prep, actor=actor, chosen_refs=effect["chosen_refs"])
            if "chosen_refs" in effect else prep)


__all__ = [
    "ACTIVATED_FIELD", "ACTIVATED_OPERATION", "ACTIVE_ZONE", "ALL_DEPENDENCIES", "BOUND_LKI_FIELD",
    "CONTROLLER_TOKEN", "CONTROLLER_UPKEEP", "COUNTER_KIND", "EVENT", "LKI_CONTEXT_KEY",
    "MODE_DEPENDENCIES", "MODE_DESTROY_ARTIFACTS_OR_ENCHANTMENTS", "MODE_DESTROY_LANDS",
    "MODE_DESTROY_NONBLACK_NO_REGEN", "MODE_LOOK_HAND_DISCARD_UP_TO", "MODE_MECHANICS",
    "MODE_PREVENT_DIVIDED_DAMAGE", "MODE_TEMPLATES", "SPEC_FIELD", "UPKEEP_DEPENDENCIES",
    "UPKEEP_FIELD", "UPKEEP_MECHANIC", "UPKEEP_OPERATION", "UPKEEP_SPEC_FIELD", "UPKEEP_TEMPLATE",
    "VALID_MODES", "VERSION", "VerseCounterSacrificeSpec", "VerseCounterUpkeepSpec",
    "VerseDestroyResult", "VerseHandDiscardPreparation", "VerseHandDiscardResult",
    "VersePreventionPlanResult", "VerseUpkeepResolutionResult", "bind_verse_counter_sacrifice",
    "capture_sacrificed_source_verse_lki", "commit_divided_damage_prevention_shields",
    "complete_look_opponent_hand_discard", "deserialize_prevention_allocations",
    "execute_verse_counter_sacrifice",
    "execute_verse_counter_upkeep", "is_closed_verse_counter_sacrifice_program",
    "parse_verse_counter_sacrifice_effect",
    "parse_verse_counter_upkeep_effect", "plan_divided_damage_prevention_shields",
    "prepare_look_opponent_hand_discard", "project_hand_discard_view",
    "read_lki_verse_count_from_context", "resolve_destroy_up_to_x", "resolve_verse_counter_upkeep",
    "verse_counter_count", "verse_counter_sacrifice_effect", "verse_counter_sacrifice_node_capabilities",
    "verse_counter_sacrifice_program_dependencies", "verse_counter_upkeep_effect",
    "verse_counter_upkeep_node_capabilities", "verse_counter_upkeep_program_dependencies",
]
