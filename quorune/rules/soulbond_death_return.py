"""Neutral owner for a creature's granted or printed optional self-death return at its controller's next upkeep.

CR 110.2a, 111.7, 400.7, 603.2, 603.5, 603.6c, 603.7, 603.10a, 608.2b, 700.4:
'When this creature dies, you may return it to the battlefield under its owner's control
at the beginning of your next upkeep.'
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from hashlib import sha256
from types import SimpleNamespace
from typing import Any

from ..ability_fragments import (
    CURRENT_ABILITY_FRAGMENT_COVERAGE,
    canonical_ability_fragments,
    granted_triggered_specs,
)
from ..characteristic_evaluation import type_parts
from ..errors import GameRuleError
from ..external_entry_state_model import PERMANENT_CARD_TYPES
from ..replacement.immutable import FrozenMap, thaw_value
from ..util import stable_json
from .death_battlefield_return import (
    DEATH_BATTLEFIELD_ARRIVALS,
    DeathBattlefieldArrival,
    decode_death_battlefield_arrivals,
)
from .effect_shape_walkers import contains_nested_key, nested_effects


FIELD = "self_death_next_upkeep_return"
VERSION = 1
CAPABILITY = "zone.return.self_death_optional_next_upkeep"
MECHANIC = "self-death-optional-next-upkeep-return"
TEMPLATE = "self-death-optional-next-upkeep-return-v1"
EVENT = "creature.dies.self"
ACTIVE_ZONE = "battlefield"
TRIGGER_EVENT = "creature.dies"
OPERATION = "schedule_self_death_next_upkeep_return"
DELAYED_OPERATION = "resolve_self_death_next_upkeep_return"
DELAYED_LABEL = "Return the original creature card to the battlefield under its owner's control"
CHOICE_OPTIONS: tuple[str, ...] = ("return", "decline")

# All reused dependency IDs are verified trusted in quorune/rules/capability-registry-shards.
REUSED_DEPENDENCIES: tuple[str, ...] = (
    "attachment.aura.typed_restriction",
    "effect.choice.optional_fixed",
    "trigger.delayed.fixed_object_action",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.composition.destination_result",
)
DEPENDENCIES: tuple[str, ...] = (CAPABILITY, *REUSED_DEPENDENCIES)

PAIRED_GRANT_DEPENDENCIES: tuple[str, ...] = (
    "pairing.soulbond",
    "continuous.soulbond.paired_grant",
    *DEPENDENCIES,
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-400-zones",
    "cr-404-graveyard",
    "cr-603-handling-triggered-abilities",
    "cr-603-delayed-triggered-abilities",
    MECHANIC,
)

_ALLOWED_SPEC_KEYS = frozenset({
    "schema_version",
    "optional",
    "destination",
    "controller_policy",
    "timing",
    "arrivals",
})
_ALLOWED_EFFECT_KEYS = frozenset({"op", "player", FIELD})
_CONTINUATION_KEYS = frozenset({
    "op",
    "player",
    FIELD,
    "_choice_actor",
    "_stack_label",
    "_arrivals",
    "_arrivals_fingerprint",
})
_ALLOWED_DOMAIN_KEYS = frozenset({
    "op",
    "schema_version",
    "stack_ref",
    "spec",
    "choice",
    "arrivals",
    "arrivals_fingerprint",
})
_OPTIONAL_DOMAIN_KEYS = frozenset({"replacement_selections"})
_ALLOWED_DELAYED_KEYS = frozenset({
    "op",
    "schema_version",
    "controller",
    "arrivals",
})
_OPTIONAL_DELAYED_KEYS = frozenset({
    "_runtime_source",
    "_replacement_selections",
    "_aura_target_refs",
})
_ALLOWED_RESPONSE_KEYS = frozenset({"choice", "action", "action_id", "choice_schema"})
_DISALLOWED_COVERAGE = frozenset({"one_or_more_event_batch", "intervening_condition"})
_EXPECTED_ARRIVALS_REF = "$context." + DEATH_BATTLEFIELD_ARRIVALS


def _is_hex_sha256(value: Any) -> bool:
    return (
        type(value) is str
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _is_nonempty_literal_str(value: Any) -> bool:
    return (
        type(value) is str
        and bool(value)
        and value == value.strip()
        and not value.startswith("$")
    )


def upkeep_return_condition(player: str) -> dict[str, str]:
    """Build the delayed trigger condition matching ``player``'s next upkeep."""
    if not _is_nonempty_literal_str(player):
        raise ValueError("Delayed upkeep return requires an exact controller seat")
    return {"player": player, "step": "upkeep"}


@dataclass(frozen=True, slots=True)
class SelfDeathNextUpkeepReturnSpec:
    """Closed specification for optional self-death return at the controller's next upkeep."""

    schema_version: int = VERSION
    optional: bool = True
    destination: str = "battlefield"
    controller_policy: str = "owner"
    timing: str = "controller_next_upkeep"
    arrivals: str = _EXPECTED_ARRIVALS_REF

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != VERSION:
            raise ValueError("Self-death upkeep return requires schema version 1")
        if type(self.optional) is not bool or self.optional is not True:
            raise ValueError("Self-death upkeep return must be optional")
        if type(self.destination) is not str or self.destination != "battlefield":
            raise ValueError("Self-death upkeep return destination must be 'battlefield'")
        if type(self.controller_policy) is not str or self.controller_policy != "owner":
            raise ValueError("Self-death upkeep return must enter under its owner's control")
        if type(self.timing) is not str or self.timing != "controller_next_upkeep":
            raise ValueError("Self-death upkeep return timing must be 'controller_next_upkeep'")
        if type(self.arrivals) is not str or self.arrivals != _EXPECTED_ARRIVALS_REF:
            raise ValueError("Self-death upkeep return must bind the sealed death arrivals")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "optional": self.optional,
            "destination": self.destination,
            "controller_policy": self.controller_policy,
            "timing": self.timing,
            "arrivals": self.arrivals,
        }

    @classmethod
    def from_dict(cls, value: Any) -> SelfDeathNextUpkeepReturnSpec:
        if not isinstance(value, Mapping):
            raise ValueError("Self-death upkeep return spec must be a mapping")
        raw = thaw_value(value)
        if not isinstance(raw, Mapping) or set(raw) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Self-death upkeep return spec has missing or unknown fields")
        return cls(
            schema_version=raw["schema_version"],
            optional=raw["optional"],
            destination=raw["destination"],
            controller_policy=raw["controller_policy"],
            timing=raw["timing"],
            arrivals=raw["arrivals"],
        )

    def effect(self, *, player: str = "$controller") -> dict[str, Any]:
        if type(player) is not str or not player:
            raise ValueError("Self-death upkeep return player must be a nonempty string")
        return {
            "op": OPERATION,
            "player": player,
            FIELD: self.to_dict(),
        }

    @classmethod
    def from_effect(
        cls,
        effect: Any,
        *,
        actor: str = "$controller",
    ) -> SelfDeathNextUpkeepReturnSpec:
        if not isinstance(effect, Mapping):
            raise ValueError("Self-death upkeep return effect must be a mapping")
        raw = thaw_value(effect)
        if (
            not isinstance(raw, Mapping)
            or set(raw) != _ALLOWED_EFFECT_KEYS
            or raw.get("op") != OPERATION
            or raw.get("player") != actor
        ):
            raise ValueError("Self-death upkeep return requires one complete controller instruction")
        return cls.from_dict(raw[FIELD])


def self_death_next_upkeep_return_effect(*, player: str = "$controller") -> dict[str, Any]:
    """Build the canonical closed effect dict for this neutral mechanic owner."""
    return SelfDeathNextUpkeepReturnSpec().effect(player=player)


def is_self_death_next_upkeep_return_effect(effect: Any) -> bool:
    """True iff ``effect`` carries this mechanic's marker key."""
    return isinstance(effect, Mapping) and FIELD in effect


def is_delayed_self_death_next_upkeep_return_effect(effect: Any) -> bool:
    """True iff ``effect`` is a delayed upkeep return payload owned by this module."""
    return isinstance(effect, Mapping) and effect.get("op") == DELAYED_OPERATION


def self_death_next_upkeep_return_node_capabilities(
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return capability dependencies when effects and target schema match this owner exactly."""
    del mechanic_ids
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        SelfDeathNextUpkeepReturnSpec.from_effect(effects[0], actor="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def self_death_next_upkeep_return_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for a matching self-death trigger program."""
    effects = tuple(getattr(program, "effects", ()) or ())
    handlers = tuple(getattr(program, "handlers", ()) or ())
    cost_schema = getattr(program, "cost_schema", None)
    cap_deps = set(getattr(program, "capability_dependencies", ()) or ())
    marked_key = contains_nested_key((effects, handlers, cost_schema), FIELD)
    if not marked_key and CAPABILITY not in cap_deps:
        return ()
    marked = tuple(
        effect
        for effect in nested_effects((*effects, *handlers))
        if is_self_death_next_upkeep_return_effect(effect)
    )
    if (
        len(marked) != 1
        or effects != marked
        or handlers
        or getattr(program, "target_schema", None) is not None
        or cost_schema is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "event_condition", None) is not None
        or getattr(program, "destination", None) is not None
    ):
        raise ValueError(
            "Self-death upkeep return requires one untargeted effect without costs, conditions, or handlers"
        )
    required = self_death_next_upkeep_return_node_capabilities(effects, None)
    coverage = set(getattr(program, "coverage", ()) or ())
    if (
        not required
        or (getattr(program, "event", None), getattr(program, "active_zone", None))
        != (EVENT, ACTIVE_ZONE)
        or not {MECHANIC, CURRENT_ABILITY_FRAGMENT_COVERAGE} <= coverage
        or _DISALLOWED_COVERAGE.intersection(coverage)
    ):
        raise ValueError(
            "Self-death upkeep return requires its exact self-death trigger contract"
        )
    return required


def is_self_death_next_upkeep_return_program(program: Any) -> bool:
    """True iff ``program`` is a closed self-death optional next-upkeep return program."""
    if program is None:
        return False
    try:
        return bool(self_death_next_upkeep_return_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError):
        return False


def has_self_death_next_upkeep_return_grant(
    host: Any,
    previous_characteristics: Mapping[str, Any],
) -> bool:
    """True iff ``previous_characteristics`` carried a granted trigger owned by this module."""
    if not isinstance(previous_characteristics, Mapping):
        return False
    fragments = canonical_ability_fragments(
        previous_characteristics.get("ability_fragments", ())
    )
    for grant in granted_triggered_specs(fragments):
        if grant.event != EVENT:
            continue
        program = host.semantics.get(grant.semantic_key)
        if program is not None and CAPABILITY in program.capability_dependencies:
            return True
    return False


def arrivals_fingerprint(arrivals: Sequence[DeathBattlefieldArrival]) -> str:
    """Compute a deterministic SHA-256 fingerprint over the sealed graveyard arrivals."""
    payload = [row.to_dict() for row in arrivals]
    return sha256(stable_json(payload).encode("utf-8")).hexdigest()


def _eligible_graveyard_arrivals(
    host: Any,
    arrivals: Sequence[DeathBattlefieldArrival],
) -> tuple[DeathBattlefieldArrival, ...]:
    return tuple(
        row
        for row in arrivals
        if row.owner in host.active_seats and row.matches(host.state.cards.get(row.object_id))
    )


def _delayed_return_template(
    arrivals: Sequence[DeathBattlefieldArrival],
    *,
    controller: str,
) -> dict[str, Any]:
    return {
        "label": DELAYED_LABEL,
        "context": {
            "dynamic_effects": [
                {
                    "op": DELAYED_OPERATION,
                    "schema_version": VERSION,
                    "controller": controller,
                    "arrivals": [row.to_dict() for row in arrivals],
                }
            ]
        },
    }


def _live_resolving_item(
    host: Any,
    actor: str,
    stack_ref: str,
    *,
    spec: SelfDeathNextUpkeepReturnSpec,
) -> tuple[Any, tuple[DeathBattlefieldArrival, ...]]:
    item = next((row for row in host.state.stack if row.ref == stack_ref), None)
    if (
        item is None
        or item.controller != actor
        or actor not in host.active_seats
        or item.context.get("currently_resolving") is not True
    ):
        raise GameRuleError("Self-death upkeep return choice lost its resolving ability")
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = (
            self_death_next_upkeep_return_runtime_dependencies(program)
            if program is not None
            else ()
        )
        if (
            not required
            or SelfDeathNextUpkeepReturnSpec.from_effect(program.effects[0]) != spec
            or not set(required) <= set(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets
            or item.context.get("event") != TRIGGER_EVENT
            or item.context.get("from") != "battlefield"
            or item.context.get("to") != "graveyard"
            or not _is_nonempty_literal_str(item.source_object_id)
            or not _is_nonempty_literal_str(item.context.get("source_logical_object_id"))
            or item.context.get("card_object_identity")
            != item.context.get("source_logical_object_id")
        ):
            raise ValueError("Self-death upkeep return lost its trusted death trigger")
        arrivals = decode_death_battlefield_arrivals(
            item.context.get(DEATH_BATTLEFIELD_ARRIVALS)
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return item, arrivals


def _extract_choice(response: Mapping[str, Any]) -> str:
    if not isinstance(response, Mapping):
        raise ValueError("Response must be a mapping")
    if any(type(key) is not str or key.startswith("_") for key in response):
        raise ValueError("Internal fields cannot be submitted in choice responses")
    unknown = set(response) - _ALLOWED_RESPONSE_KEYS
    if unknown:
        raise ValueError("Choice response contains unexpected fields")
    choice = response.get("choice")
    if choice is None:
        return "decline"
    if type(choice) is not str or choice not in CHOICE_OPTIONS:
        raise ValueError("Unsupported choice response value")
    return choice


def prepare_self_death_next_upkeep_return(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Issue the trigger controller's optional choice to schedule next-upkeep return."""
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError(
            "Self-death upkeep return choice requires its original resolving controller"
        )
    try:
        spec = SelfDeathNextUpkeepReturnSpec.from_effect(effect, actor=context.actor)
        _, arrivals = _live_resolving_item(
            host, context.actor, context.stack_ref, spec=spec
        )
        eligible = _eligible_graveyard_arrivals(host, arrivals)
    except (GameRuleError, TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    if not eligible:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="No eligible creature card remains in the graveyard to return.",
        )
    fingerprint = arrivals_fingerprint(eligible)
    serialized_arrivals = tuple(FrozenMap(row.to_dict()) for row in eligible)
    continuation_effect = FrozenMap({
        **dict(effect),
        "_choice_actor": context.actor,
        "_stack_label": context.stack_label,
        "_arrivals": serialized_arrivals,
        "_arrivals_fingerprint": fingerprint,
    })
    return requested_preparation(
        prompt=(
            "Return it to the battlefield under its owner's control "
            "at the beginning of your next upkeep?"
        ),
        choice=ScalarChoice(
            field_name="choice",
            legal_values=CHOICE_OPTIONS,
            optional=True,
        ),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": OPERATION,
            "arrivals": [row.to_dict() for row in eligible],
            "destination": spec.destination,
            "controller_policy": spec.controller_policy,
            "timing": spec.timing,
        }),
        continuation_effect=continuation_effect,
    )


def complete_self_death_next_upkeep_return(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the controller's optional choice and emit a scheduling domain intent."""
    from ..semantic_choices.model import (
        SemanticChoiceCompletion,
        SemanticChoiceError,
        intent_completion,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    if set(effect) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("Self-death upkeep return continuation is malformed")
    try:
        actor = effect["_choice_actor"]
        fingerprint = effect["_arrivals_fingerprint"]
        arrivals = decode_death_battlefield_arrivals(effect["_arrivals"])
        raw_effect = {
            "op": effect["op"],
            "player": effect["player"],
            FIELD: effect[FIELD],
        }
        spec = SelfDeathNextUpkeepReturnSpec.from_effect(raw_effect, actor=actor)
        if (
            actor not in query.active_seats
            or actor != continuation.semantic_frame.controller
            or not _is_hex_sha256(fingerprint)
            or not arrivals
            or arrivals_fingerprint(arrivals) != fingerprint
        ):
            raise ValueError("Self-death upkeep return continuation identity is invalid")
        _, live_arrivals = _live_resolving_item(
            host, actor, continuation.stack_ref, spec=spec
        )
        eligible = _eligible_graveyard_arrivals(host, live_arrivals)
        if not eligible or arrivals_fingerprint(eligible) != fingerprint:
            raise ValueError("Eligible graveyard arrivals changed before choice completion")
        choice = _extract_choice(response)
    except (GameRuleError, TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    if choice == "decline":
        return SemanticChoiceCompletion()

    domain_effect = {
        "op": OPERATION,
        "schema_version": VERSION,
        "stack_ref": continuation.stack_ref,
        "spec": spec.to_dict(),
        "choice": "return",
        "arrivals": [row.to_dict() for row in eligible],
        "arrivals_fingerprint": fingerprint,
    }
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect=domain_effect,
            reason=continuation.note or continuation.semantic_frame.semantic_program_id,
        ),
    )


def execute_schedule_self_death_next_upkeep_return(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> str | None:
    """Atomically schedule the once-only delayed trigger for ``actor``'s next upkeep."""
    from ..trigger_processing import schedule_delayed_trigger

    del reason
    if operation != OPERATION or not isinstance(effect, Mapping):
        raise GameRuleError("Self-death upkeep return operation is unsupported")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or not _ALLOWED_DOMAIN_KEYS.issubset(raw)
        or set(raw) - _ALLOWED_DOMAIN_KEYS - _OPTIONAL_DOMAIN_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get("schema_version")) is not int
        or raw.get("schema_version") != VERSION
        or raw.get("choice") != "return"
    ):
        raise GameRuleError("Self-death upkeep return command payload is malformed")

    stack_ref = raw["stack_ref"]
    fingerprint = raw["arrivals_fingerprint"]
    if (
        not _is_nonempty_literal_str(stack_ref)
        or not _is_hex_sha256(fingerprint)
        or not isinstance(raw.get("replacement_selections", ()), (list, tuple))
    ):
        raise GameRuleError("Self-death upkeep return command fields are malformed")

    try:
        spec = SelfDeathNextUpkeepReturnSpec.from_dict(raw["spec"])
        claimed_arrivals = decode_death_battlefield_arrivals(raw["arrivals"])
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    with host.transaction():
        item, live_arrivals = _live_resolving_item(host, actor, stack_ref, spec=spec)
        eligible = _eligible_graveyard_arrivals(host, live_arrivals)
        if (
            not eligible
            or eligible != claimed_arrivals
            or arrivals_fingerprint(eligible) != fingerprint
        ):
            raise GameRuleError("Self-death upkeep return lost its sealed graveyard arrivals")
        delayed = schedule_delayed_trigger(
            host,
            controller=actor,
            label=DELAYED_LABEL,
            event_kind="step.begin",
            condition=upkeep_return_condition(actor),
            stack_template=_delayed_return_template(eligible, controller=actor),
            source_object_id=item.source_object_id,
            source_logical_object_id=item.context["source_logical_object_id"],
            referred_object_ids=tuple(row.object_id for row in eligible),
            once=True,
        )
        host._log(
            actor,
            "trigger.self_death_next_upkeep_scheduled",
            "Scheduled returning the original creature card at the controller's next upkeep.",
            {
                "arrivals": [row.reference for row in eligible],
                "delayed_trigger_ref": delayed.ref,
            },
            importance=1,
            changed_objects=[row.object_id for row in eligible],
        )
        return delayed.ref


def validate_delayed_self_death_next_upkeep_return_effect(
    effect: Mapping[str, Any],
) -> tuple[str, tuple[DeathBattlefieldArrival, ...]]:
    """Validate a delayed upkeep return payload and return ``(controller, arrivals)``."""
    if not isinstance(effect, Mapping):
        raise ValueError("Delayed upkeep return payload must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or not _ALLOWED_DELAYED_KEYS.issubset(raw)
        or set(raw) - _ALLOWED_DELAYED_KEYS - _OPTIONAL_DELAYED_KEYS
        or raw.get("op") != DELAYED_OPERATION
        or type(raw.get("schema_version")) is not int
        or raw.get("schema_version") != VERSION
    ):
        raise ValueError("Delayed upkeep return payload is malformed")
    controller = raw["controller"]
    if not _is_nonempty_literal_str(controller):
        raise ValueError("Delayed upkeep return requires an exact controller seat")
    replacement_selections = raw.get("_replacement_selections", ())
    if not isinstance(replacement_selections, (list, tuple)):
        raise ValueError("Delayed upkeep return replacement selections must be a sequence")
    arrivals = decode_death_battlefield_arrivals(raw["arrivals"])
    aura_refs = raw.get("_aura_target_refs", {})
    if (
        not isinstance(aura_refs, Mapping)
        or not set(aura_refs) <= {row.object_id for row in arrivals}
        or any(not _is_nonempty_literal_str(ref) for ref in aura_refs.values())
    ):
        raise ValueError("Delayed upkeep return Aura choices require its original arrivals")
    return controller, arrivals


def execute_delayed_self_death_next_upkeep_return(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = DELAYED_OPERATION,
    reason: str = DELAYED_OPERATION,
) -> tuple[str, ...]:
    """Resolve the delayed next-upkeep trigger returning surviving graveyard arrivals under their owners' control."""
    from ..zone_transitions import ZoneTransitionOwner

    if operation != DELAYED_OPERATION or not isinstance(effect, Mapping):
        raise GameRuleError("Delayed upkeep return operation is unsupported")
    try:
        controller, arrivals = validate_delayed_self_death_next_upkeep_return_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    stack = host.state.stack
    item = stack[-1] if stack else None
    if (
        item is None
        or item.controller != actor
        or actor not in host.active_seats
        or item.context.get("currently_resolving") is not True
    ):
        raise GameRuleError("Delayed upkeep return lost its resolving stack item")

    delay_ref = item.context.get("delayed_trigger_ref")
    clock = next((row for row in host.state.delayed_triggers if row.ref == delay_ref), None)
    copied_from = item.context.get("copied_from_stack")
    copied = type(copied_from) is str and bool(copied_from) and copied_from != item.ref
    expected_template = _delayed_return_template(arrivals, controller=controller)
    if (
        clock is None
        or clock.once is not True
        or clock.active
        or item.context.get("event") != "step.begin"
        or clock.event_kind != "step.begin"
        or dict(clock.condition) != upkeep_return_condition(clock.controller)
        or (clock.controller != controller and not copied)
        or (clock.controller != item.controller and not copied)
        or clock.stack_template != expected_template
        or item.context.get("dynamic_effects") != expected_template["context"]["dynamic_effects"]
    ):
        raise GameRuleError("Delayed upkeep return requires its original controller upkeep trigger")

    cards = tuple(
        card
        for row in arrivals
        if row.owner in host.active_seats
        and row.matches(card := host.state.cards.get(row.object_id))
        and type_parts(str(host._effective_card_data(card).get("type_line") or ""))[0]
        & PERMANENT_CARD_TYPES
    )
    if not cards:
        return ()

    raw = thaw_value(effect)
    aura_refs = raw.get("_aura_target_refs", {})
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((card.object_id, "battlefield") for card in cards),
        reason=reason,
        destination_controllers={card.object_id: card.owner for card in cards},
        putting_players={card.object_id: actor for card in cards},
        replacement_selections=tuple(raw.get("_replacement_selections", ())),
        aura_target_refs={
            card.object_id: aura_refs[card.object_id]
            for card in cards
            if card.object_id in aura_refs
        },
    )
    return tuple(card.ref for card in moved if card.zone == "battlefield")


def runtime_source_stub(stack_ref: str) -> SimpleNamespace:
    """Internal helper unused by runtime; kept minimal for hook signatures."""
    return SimpleNamespace(stack_ref=stack_ref)


__all__ = [
    "ACTIVE_ZONE",
    "CAPABILITY",
    "CHOICE_OPTIONS",
    "CORE_MECHANICS",
    "DELAYED_LABEL",
    "DELAYED_OPERATION",
    "DEPENDENCIES",
    "EVENT",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "PAIRED_GRANT_DEPENDENCIES",
    "REUSED_DEPENDENCIES",
    "SelfDeathNextUpkeepReturnSpec",
    "TEMPLATE",
    "TRIGGER_EVENT",
    "VERSION",
    "arrivals_fingerprint",
    "complete_self_death_next_upkeep_return",
    "execute_delayed_self_death_next_upkeep_return",
    "execute_schedule_self_death_next_upkeep_return",
    "has_self_death_next_upkeep_return_grant",
    "is_delayed_self_death_next_upkeep_return_effect",
    "is_self_death_next_upkeep_return_effect",
    "is_self_death_next_upkeep_return_program",
    "prepare_self_death_next_upkeep_return",
    "self_death_next_upkeep_return_effect",
    "self_death_next_upkeep_return_node_capabilities",
    "self_death_next_upkeep_return_runtime_dependencies",
    "upkeep_return_condition",
    "validate_delayed_self_death_next_upkeep_return_effect",
]
