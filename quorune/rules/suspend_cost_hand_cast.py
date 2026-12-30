"""Neutral owner for casting a spell with Suspend from hand paying its suspend cost.

CR 118.9, 601.2, 602.2, 702.62a:
``{T}: You may cast a spell with suspend from your hand. If you do, pay its
suspend cost rather than its mana cost. Activate only as a sorcery.``

Reuses strictly existing trusted capabilities (zero new capabilities):
- ``casting.alternative_cost.fixed_public``
- ``casting.lifecycle.fixed_public``
- ``casting.lifecycle.fixed_zone_cast``
- ``zone.change.destination_replacement``
- ``zone.move.fixed_public_set``

Inspects compiled cast-lifecycle handlers only (fixed ``FixedCastLifecycleSpec``
and variable ``VariableSuspendSpec``) — zero raw text parsing at runtime.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..cast_lifecycles import FIXED_CAST_LIFECYCLE_RUNTIME_EVENT, FixedCastLifecycleKind
from ..cast_timing import type_line_has_card_type
from ..compiled_cast_lifecycles import compiled_fixed_cast_lifecycle_spec
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.context import SemanticNodeError
from ..util import mana_cost_to_vector
from .variable_suspend import (
    VARIABLE_SUSPEND_HANDLER_ID,
    VariableSuspendError,
    VariableSuspendSpec,
)


OPERATION = "cast_hand_spell_for_suspend_cost"
MECHANIC = "cast-hand-spell-for-suspend-cost"
TEMPLATE = "cast-hand-spell-for-suspend-cost-v1"
HANDLER_ID = "choice.cast_hand_spell_for_suspend_cost.v1"
VERSION = 1

OPS: frozenset[str] = frozenset({OPERATION})

ALTERNATIVE_COST_MARKER = "suspend_cost_hand_cast"
EVENT_CODE = "casting.suspend_cost_hand_cast"

CORE_MECHANICS: tuple[str, ...] = (
    MECHANIC,
    "cr-118-9-alternative-costs",
    "cr-601-2-casting-spells",
    "cr-602-2-activated-abilities",
    "cr-702-62-suspend",
)

DEPENDENCIES: tuple[str, ...] = (
    "casting.alternative_cost.fixed_public",
    "casting.lifecycle.fixed_public",
    "casting.lifecycle.fixed_zone_cast",
    "zone.change.destination_replacement",
    "zone.move.fixed_public_set",
)

_ALLOWED_EFFECT_KEYS: frozenset[str] = frozenset(
    {"op", "schema_version", "origin_zone", "alternative_cost", "timing", "source"}
)
_CONTINUATION_CHOOSE_CARD_KEYS: frozenset[str] = frozenset(
    {
        "op",
        "schema_version",
        "origin_zone",
        "alternative_cost",
        "timing",
        "source",
        "_choice_actor",
        "_source_ref",
        "_stack_ref",
        "_stage",
        "_candidates",
    }
)
_CONTINUATION_CHOOSE_TARGETS_KEYS: frozenset[str] = frozenset(
    {
        "op",
        "schema_version",
        "origin_zone",
        "alternative_cost",
        "timing",
        "source",
        "_choice_actor",
        "_source_ref",
        "_stack_ref",
        "_stage",
        "_chosen_ref",
        "_expected_logical",
        "_spec_kind",
        "_x_value",
        "_payment_response",
    }
)
_SORCERY_PHASES: frozenset[str] = frozenset({"precombat_main", "postcombat_main"})
_CANONICAL_TAP_COST_SCHEMA: dict[str, Any] = {
    "text": "{T}",
    "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
    "complex_symbols": [],
    "tap_source": True,
    "untap_source": False,
    "discard_source": False,
    "sacrifice_source": False,
    "exile_source": False,
    "life_payment": 0,
    "energy_payment": 0,
    "loyalty_delta": None,
    "source_counter_removal_cost": None,
    "choices": [],
    "uncompiled_costs": [],
}


def sorcery_tap_cost_schema() -> dict[str, Any]:
    """Return canonical cost schema for ``{T}: ... Activate only as a sorcery.``."""
    return {"tap_source": True, "timing": "sorcery"}


def _is_valid_tap_cost_schema(cost_schema: Any) -> bool:
    if not isinstance(cost_schema, Mapping):
        return False
    thawed = thaw_value(cost_schema)
    return thawed == sorcery_tap_cost_schema() or thawed == _CANONICAL_TAP_COST_SCHEMA


def suspend_cost_hand_cast_effect(*, source: str = "$source") -> dict[str, Any]:
    """Build a closed unbound ``cast_hand_spell_for_suspend_cost`` instruction."""
    if source != "$source":
        raise ValueError("Unbound suspend_cost_hand_cast requires source='$source'")
    return {
        "op": OPERATION,
        "schema_version": VERSION,
        "origin_zone": "hand",
        "alternative_cost": "suspend",
        "timing": "sorcery",
        "source": source,
    }


def decode_suspend_cost_hand_cast(effect: Mapping[str, Any]) -> dict[str, Any]:
    """Strictly validate an unbound ``cast_hand_spell_for_suspend_cost`` instruction."""
    if not isinstance(effect, Mapping):
        raise ValueError("cast_hand_spell_for_suspend_cost effect must be a mapping")
    if set(effect) != _ALLOWED_EFFECT_KEYS:
        raise ValueError("cast_hand_spell_for_suspend_cost effect fields are malformed")
    if (
        effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or effect.get("schema_version") != VERSION
        or effect.get("origin_zone") != "hand"
        or effect.get("alternative_cost") != "suspend"
        or effect.get("timing") != "sorcery"
        or effect.get("source") != "$source"
    ):
        raise ValueError("cast_hand_spell_for_suspend_cost contains invalid field values")
    return dict(effect)


def suspend_cost_hand_cast_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff node shape, cost, and mechanics match."""
    if target_schema is not None:
        return ()
    if not _is_valid_tap_cost_schema(cost_schema):
        return ()
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or effects[0].get("op") != OPERATION
    ):
        return ()
    if not set(CORE_MECHANICS).issubset(set(mechanic_ids)):
        return ()
    try:
        decode_suspend_cost_hand_cast(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def suspend_cost_hand_cast_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused trusted capabilities for a compiled activated program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ()) or ()
    if not any(isinstance(e, Mapping) and e.get("op") == OPERATION for e in effects):
        return ()
    handlers = getattr(program, "handlers", ()) or ()
    non_catalog_handlers = [
        h for h in handlers
        if not (
            getattr(program, "event", None) == "activate"
            and isinstance(h, Mapping)
            and h.get("handler_id") == "activation.catalog.pinned.v1"
        )
    ]
    if non_catalog_handlers or getattr(program, "active_zone", None) != "battlefield":
        raise ValueError("cast_hand_spell_for_suspend_cost requires a battlefield activated ability")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    required = suspend_cost_hand_cast_node_capabilities(
        effects=effects,
        target_schema=getattr(program, "target_schema", None),
        mechanic_ids=tuple(dict.fromkeys((*CORE_MECHANICS, *coverage))),
        cost_schema=getattr(program, "cost_schema", None),
    )
    if not required:
        raise ValueError("cast_hand_spell_for_suspend_cost program has an invalid shape")
    return required


def is_suspend_cost_hand_cast_program(program: Any) -> bool:
    """Return True iff ``program`` is a closed suspend-cost hand-cast activation."""
    try:
        return bool(suspend_cost_hand_cast_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError):
        return False


def compiled_variable_suspend_spec(host: Any, card: Any) -> VariableSuspendSpec | None:
    """Return the compiled ``VariableSuspendSpec`` for ``card`` without reading raw text."""
    record = host.card_record(card)
    if (
        record is None
        or card.object_kind != "card"
        or card.annotations.get("copy_overrides") is not None
    ):
        return None
    programs = host.semantics.runtime_handler_programs_for_oracle(
        record.oracle_id,
        active_zone="all",
        event=FIXED_CAST_LIFECYCLE_RUNTIME_EVENT,
    )
    for program in programs:
        if not host.semantic_program_is_current_trusted(program):
            continue
        for handler in getattr(program, "handlers", ()) or ():
            if not isinstance(handler, Mapping):
                continue
            if handler.get("handler_id") != VARIABLE_SUSPEND_HANDLER_ID:
                continue
            raw = handler.get("lifecycle")
            if not isinstance(raw, Mapping):
                continue
            try:
                return VariableSuspendSpec.from_dict(raw)
            except (VariableSuspendError, TypeError, ValueError):
                continue
    return None


def suspend_hand_cast_spec(host: Any, card: Any) -> tuple[str, Any] | None:
    """Return ``("fixed", FixedCastLifecycleSpec)`` or ``("variable", VariableSuspendSpec)``."""
    fixed = compiled_fixed_cast_lifecycle_spec(host, card, FixedCastLifecycleKind.SUSPEND)
    if fixed is not None:
        return ("fixed", fixed)
    variable = compiled_variable_suspend_spec(host, card)
    if variable is not None:
        return ("variable", variable)
    return None


def can_cast_hand_card_for_suspend_cost(host: Any, card: Any, *, actor: str) -> bool:
    """Return True iff ``card`` is an owned nonland card in hand with printed Suspend."""
    if card.zone != "hand" or card.owner != actor or card.object_kind != "card":
        return False
    type_line = str(host._effective_card_data(card).get("type_line") or "")
    if type_line_has_card_type(type_line, "land"):
        return False
    return suspend_hand_cast_spec(host, card) is not None


def suspend_hand_cast_requirements(
    spec_kind: str,
    spec: Any,
    *,
    x_value: int | None = None,
) -> dict[str, int]:
    """Compute exact mana requirements for casting a card via its Suspend cost."""
    if spec_kind == "fixed":
        if x_value is not None:
            raise GameRuleError("Fixed Suspend cost does not accept an X value")
        raw_cost = getattr(spec, "mana_cost", None)
        if isinstance(raw_cost, Mapping):
            requirements = thaw_value(raw_cost)
        else:
            mana_cost = str(raw_cost or "")
            requirements, complex_symbols = mana_cost_to_vector(mana_cost)
            if complex_symbols:
                raise GameRuleError(f"Unsupported complex symbols in Suspend cost: {mana_cost!r}")
        return {k: int(v) for k, v in requirements.items() if int(v) > 0}
    if spec_kind == "variable":
        try:
            requirements = spec.requirements_for_x(x_value)
        except (VariableSuspendError, TypeError, ValueError) as exc:
            raise GameRuleError(str(exc)) from exc
        return {k: int(v) for k, v in requirements.items() if int(v) > 0}
    raise GameRuleError(f"Unsupported Suspend spec kind: {spec_kind!r}")


def eligible_hand_suspend_cast_cards(host: Any, actor: str) -> list[Any]:
    """Return all owned nonland hand cards with printed fixed or variable Suspend."""
    player = host.state.players.get(actor)
    if player is None:
        return []
    result: list[Any] = []
    for object_id in player.zones.get("hand", ()):
        card = host.state.cards.get(object_id)
        if card is not None and can_cast_hand_card_for_suspend_cost(host, card, actor=actor):
            result.append(card)
    return result


def _validate_sorcery_activation(host: Any, actor: str, source_card_ref: str) -> Any:
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError(f"Actor {actor!r} is not an active seat")
    if host.state.active_player != actor:
        raise GameRuleError("May activate only as a sorcery during your own turn")
    if host.state.phase not in _SORCERY_PHASES or host.state.stack:
        raise GameRuleError("May activate only as a sorcery during a main phase with an empty stack")
    source = None
    for card in host.state.cards.values():
        if card.ref == source_card_ref and card.zone == "battlefield":
            source = card
            break
    if source is None or source.phased_out or source.controller != actor:
        raise GameRuleError("Activation source must be an active battlefield permanent you control")
    if source.tapped:
        raise GameRuleError("Activation source is already tapped")
    return source


@dataclass(frozen=True, slots=True)
class SuspendCostHandCastIntent:
    """Intent to cast a chosen hand card paying its Suspend cost (or decline)."""

    actor: str
    source_ref: str
    stack_ref: str
    chosen_hand_ref: str | None = None
    expected_logical_object_id: str | None = None
    x_value: int | None = None
    targets: tuple[str, ...] | FrozenMap | None = None
    payment_response: FrozenMap = field(default_factory=lambda: FrozenMap({"auto_pay": True}))
    reason: str = OPERATION

    def __post_init__(self) -> None:
        if type(self.actor) is not str or not self.actor:
            raise GameRuleError("SuspendCostHandCastIntent requires a valid actor")
        if self.chosen_hand_ref is not None and (
            type(self.chosen_hand_ref) is not str or not self.chosen_hand_ref
        ):
            raise GameRuleError("chosen_hand_ref must be None or a nonempty string")
        if isinstance(self.targets, Mapping) and not isinstance(self.targets, FrozenMap):
            object.__setattr__(self, "targets", FrozenMap(self.targets))
        elif isinstance(self.targets, list):
            object.__setattr__(self, "targets", tuple(str(t) for t in self.targets))
        elif isinstance(self.targets, tuple):
            object.__setattr__(self, "targets", tuple(str(t) for t in self.targets))
        elif self.targets is not None and not isinstance(self.targets, FrozenMap):
            raise GameRuleError("targets must be None, a sequence of refs, or a mapping")
        if not isinstance(self.payment_response, FrozenMap):
            object.__setattr__(self, "payment_response", FrozenMap(self.payment_response))


INTENT_TYPES: tuple[type, ...] = (SuspendCostHandCastIntent,)


def bind_suspend_cost_hand_cast_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> SuspendCostHandCastIntent | None:
    """Return ``None`` for the choice step; bind only explicit resolved intents."""
    del host, item
    op = raw_effect.get("op")
    if op not in OPS:
        return None
    if type(raw_effect.get("schema_version")) is not int or raw_effect.get("schema_version") != VERSION:
        raise SemanticNodeError(f"{OPERATION} requires schema_version={VERSION}")
    return None


def _spell_target_schema(host: Any, card: Any) -> Mapping[str, Any] | None:
    """Return the compiled spell target schema for ``card``, or ``None`` if untargeted."""
    record = host.card_record(card)
    if record is None:
        return None
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return None
    face = record.faces[0] if getattr(record, "faces", ()) else None
    face_key = str(face.get("name") or "") if isinstance(face, Mapping) else "front"
    program = semantics.get(f"{record.oracle_id}:spell:{face_key}")
    if program is None:
        return None
    schema = getattr(program, "target_schema", None)
    return schema if isinstance(schema, Mapping) else None


def _cast_selected_hand_card_for_suspend_cost(
    host: Any,
    *,
    actor: str,
    source_ref: str,
    chosen_hand_ref: str | None,
    expected_logical_object_id: str | None = None,
    x_value: int | None = None,
    targets: Any = None,
    payment_response: Mapping[str, Any] | None = None,
    source_card: Any = None,
) -> dict[str, Any]:
    """Cast a chosen hand card through the canonical ``host._cast`` pipeline.

    Uses ``authorized_cost_option`` with ``authorized_from_zone="hand"``,
    ``force_without_mana_cost=False``, ``ignore_priority=True``,
    ``ignore_timing=True``, and ``during_resolution=True`` so CR 601.2b/c/f/i
    (targets, ``semantic_key``, additional costs, cost modifiers, static
    prohibitions, ``spell.cast`` triggers, storm counts, and normal resolution)
    all run canonically.
    """
    if chosen_hand_ref is None:
        source_label = source_card.printed_name if source_card is not None else source_ref
        payload = {
            "source": source_ref,
            "declined": True,
            "cast_ref": None,
            "requirements": {},
        }
        host._log(
            actor,
            EVENT_CODE,
            f"{actor} resolved {source_label} and declined to cast a spell from hand.",
            payload,
            importance=2,
            changed_objects=[source_card.object_id] if source_card is not None else [],
            changed_players=[actor],
        )
        return payload

    card = None
    for candidate in host.state.cards.values():
        if candidate.ref == chosen_hand_ref and candidate.zone == "hand":
            card = candidate
            break
    if card is None or not can_cast_hand_card_for_suspend_cost(host, card, actor=actor):
        raise GameRuleError("Chosen card must be an owned nonland card in your hand with suspend")
    if (
        expected_logical_object_id is not None
        and card.logical_object_id != expected_logical_object_id
    ):
        raise GameRuleError("Chosen card changed identity before casting")
    found = suspend_hand_cast_spec(host, card)
    if found is None:
        raise GameRuleError("Chosen card does not have a compiled Suspend cost")
    spec_kind, spec = found
    requirements = suspend_hand_cast_requirements(spec_kind, spec, x_value=x_value)
    if requirements and not host._cost_is_affordable(actor, requirements, spend_context=None):
        raise GameRuleError("Insufficient mana to pay the chosen card's suspend cost")

    option_id = f"suspend:{card.ref}"
    authorized_option: dict[str, Any] = {
        "id": option_id,
        "kind": "alternate",
        "label": f"Cast {card.printed_name} paying its suspend cost",
        "requirements": host._mana_vector(requirements),
    }
    raw_pay = dict(payment_response or {"auto_pay": True})
    raw_pay.pop("card", None)
    raw_pay.pop("from", None)
    raw_pay.pop("cost_option", None)
    cast_payload: dict[str, Any] = {
        "card": card.ref,
        "from": "hand",
        "cost_option": option_id,
        **raw_pay,
    }
    if x_value is not None:
        cast_payload["x"] = x_value
    if targets is not None:
        thawed_targets = thaw_value(targets)
        cast_payload["targets"] = (
            dict(thawed_targets) if isinstance(thawed_targets, Mapping) else list(thawed_targets)
        )

    before_stack_ids = {s.stack_id for s in host.state.stack}
    with host.transaction():
        host._cast(
            actor,
            cast_payload,
            authorized_from_zone="hand",
            authorized_cost_option=authorized_option,
            force_without_mana_cost=False,
            ignore_priority=True,
            ignore_timing=True,
            during_resolution=True,
        )
        new_item = next(
            (
                s
                for s in reversed(host.state.stack)
                if s.stack_id not in before_stack_ids and s.card_object_id == card.object_id
            ),
            None,
        )
        if new_item is None or host.state.cards[card.object_id].zone != "stack":
            raise GameRuleError("Chosen card was not placed onto the stack by canonical cast")
        new_item.context["alternative_cost"] = "suspend"
        new_item.context["alternative_cost_marker"] = ALTERNATIVE_COST_MARKER
        new_item.context["paid_suspend_cost"] = True
        new_item.context["suspend_spec_kind"] = spec_kind
        new_item.context["suspend_requirements"] = dict(requirements)
        new_item.context["source_ref"] = source_ref
        new_item.context["origin_zone"] = "hand"

    payload = {
        "source": source_ref,
        "declined": False,
        "cast_ref": card.ref,
        "stack_ref": new_item.ref,
        "spec_kind": spec_kind,
        "x_value": x_value,
        "requirements": dict(requirements),
    }
    changed_objects = [card.object_id]
    if source_card is not None:
        changed_objects.insert(0, source_card.object_id)
    host._log(
        actor,
        EVENT_CODE,
        f"{actor} cast {card.printed_name} from hand paying its suspend cost.",
        payload,
        importance=2,
        changed_objects=changed_objects,
        changed_players=[actor],
    )
    return payload


def execute_suspend_cost_hand_cast_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    """Execute a bound ``SuspendCostHandCastIntent`` against live state.

    Activation timing (sorcery speed) and ``{T}`` were already validated and paid
    when the activated ability was put on the stack (CR 602.2, 113.7a).
    """
    if not isinstance(intent, SuspendCostHandCastIntent):
        raise SemanticNodeError(f"Unsupported suspend-cost hand-cast intent: {type(intent).__name__}")
    if intent.actor not in sink.active_seats:
        raise GameRuleError(f"Actor {intent.actor!r} is not an active seat")
    source_card = None
    for candidate in sink.state.cards.values():
        if candidate.ref == intent.source_ref:
            source_card = candidate
            break
    payload = _cast_selected_hand_card_for_suspend_cost(
        sink,
        actor=intent.actor,
        source_ref=intent.source_ref,
        chosen_hand_ref=intent.chosen_hand_ref,
        expected_logical_object_id=intent.expected_logical_object_id,
        x_value=intent.x_value,
        targets=intent.targets,
        payment_response=thaw_value(intent.payment_response),
        source_card=source_card,
    )
    return intent.actor, payload


def _eligible_affordable_candidates(host: Any, actor: str) -> dict[str, tuple[str, str, str]]:
    """Return ``{ref: (object_id, logical_object_id, spec_kind)}`` for affordable hand cards."""
    candidates: dict[str, tuple[str, str, str]] = {}
    for card in eligible_hand_suspend_cast_cards(host, actor):
        found = suspend_hand_cast_spec(host, card)
        if found is None:
            continue
        spec_kind, spec = found
        try:
            probe_x = 1 if spec_kind == "variable" else None
            reqs = suspend_hand_cast_requirements(spec_kind, spec, x_value=probe_x)
        except GameRuleError:
            continue
        if reqs and not host._cost_is_affordable(actor, reqs, spend_context=None):
            continue
        candidates[card.ref] = (card.object_id, card.logical_object_id, spec_kind)
    return candidates


def prepare_suspend_cost_hand_cast(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Prepare the private hand-card choice or follow-up target choice."""
    from ..semantic_choices.model import (
        AutoContinue,
        ObjectChoice,
        SemanticChoiceError,
        TargetAssignmentChoice,
        requested_preparation,
    )

    if not isinstance(effect, Mapping):
        raise SemanticChoiceError("cast_hand_spell_for_suspend_cost effect must be a mapping")
    if (
        effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or effect.get("schema_version") != VERSION
        or effect.get("origin_zone") != "hand"
        or effect.get("alternative_cost") != "suspend"
        or effect.get("timing") != "sorcery"
    ):
        raise SemanticChoiceError("cast_hand_spell_for_suspend_cost effect is malformed")
    actor = str(effect.get("_choice_actor") or effect.get("player") or getattr(context, "actor", "") or "")
    if not actor or actor not in host.active_seats:
        raise SemanticChoiceError("cast_hand_spell_for_suspend_cost requires an active actor")
    source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
    stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or source_ref)
    stage = str(effect.get("_stage") or "choose_card")

    if stage == "choose_targets":
        chosen_ref = str(effect.get("_chosen_ref") or "")
        expected_logical = str(effect.get("_expected_logical") or "")
        card = next(
            (c for c in host.state.cards.values() if c.ref == chosen_ref and c.zone == "hand"),
            None,
        )
        if (
            card is None
            or card.logical_object_id != expected_logical
            or not can_cast_hand_card_for_suspend_cost(host, card, actor=actor)
        ):
            return AutoContinue(reason="Chosen suspend card is no longer available in hand.")
        target_schema = _spell_target_schema(host, card)
        if target_schema is None:
            return AutoContinue(reason="Chosen suspend card requires no targets.")
        continuation = FrozenMap(
            {
                "op": OPERATION,
                "schema_version": VERSION,
                "origin_zone": "hand",
                "alternative_cost": "suspend",
                "timing": "sorcery",
                "source": str(effect.get("source") or "$source"),
                "_choice_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_stage": "choose_targets",
                "_chosen_ref": chosen_ref,
                "_expected_logical": expected_logical,
                "_spec_kind": str(effect.get("_spec_kind") or "fixed"),
                "_x_value": effect.get("_x_value"),
                "_payment_response": FrozenMap(thaw_value(effect.get("_payment_response") or {"auto_pay": True})),
            }
        )
        return requested_preparation(
            prompt="Choose targets for the spell with suspend you are casting from your hand.",
            choice=TargetAssignmentChoice(
                target_schema=FrozenMap(target_schema),
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "source_ref": source_ref,
                    "controller": actor,
                    "alternative_cost": "suspend",
                    "stage": "choose_targets",
                }
            ),
            continuation_effect=continuation,
        )

    if stage != "choose_card":
        raise SemanticChoiceError(f"Unknown cast_hand_spell_for_suspend_cost stage: {stage!r}")

    candidates = _eligible_affordable_candidates(host, actor)
    if not candidates:
        return AutoContinue(
            reason="No affordable cards with suspend in hand.",
        )

    legal_refs = tuple(sorted(candidates))
    continuation = FrozenMap(
        {
            "op": OPERATION,
            "schema_version": VERSION,
            "origin_zone": "hand",
            "alternative_cost": "suspend",
            "timing": "sorcery",
            "source": str(effect.get("source") or "$source"),
            "_choice_actor": actor,
            "_source_ref": source_ref,
            "_stack_ref": stack_ref,
            "_stage": "choose_card",
            "_candidates": {ref: list(meta) for ref, meta in candidates.items()},
        }
    )
    return requested_preparation(
        prompt=(
            "You may cast a spell with suspend from your hand. "
            "If you do, pay its suspend cost rather than its mana cost."
        ),
        choice=ObjectChoice(
            field_name="chosen_ref",
            legal_refs=legal_refs,
            zones=("hand",),
            minimum=0,
            optional=True,
            visibility="actor_private",
            owner_relation="self",
        ),
        public_context=FrozenMap(
            {
                "source_ref": source_ref,
                "controller": actor,
                "alternative_cost": "suspend",
                "eligible_count": len(legal_refs),
            }
        ),
        continuation_effect=continuation,
    )


def _normalize_targets(raw_targets: Any) -> tuple[str, ...] | FrozenMap:
    if isinstance(raw_targets, Mapping):
        return FrozenMap(thaw_value(raw_targets))
    if isinstance(raw_targets, (list, tuple)) and all(type(t) is str for t in raw_targets):
        return tuple(raw_targets)
    from ..semantic_choices.model import SemanticChoiceError

    raise SemanticChoiceError(f"targets must be a sequence of refs or mapping, got {raw_targets!r}")


def complete_suspend_cost_hand_cast(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate hand card selection and (when targeted) target selection."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError, intent_completion

    if not isinstance(response, Mapping):
        raise SemanticChoiceError("cast_hand_spell_for_suspend_cost response must be a mapping")

    eff = continuation.effect if hasattr(continuation, "effect") else continuation
    if not isinstance(eff, Mapping):
        raise SemanticChoiceError("cast_hand_spell_for_suspend_cost continuation is malformed")

    stage = str(eff.get("_stage") or "choose_card")
    if stage == "choose_targets":
        if set(eff) != _CONTINUATION_CHOOSE_TARGETS_KEYS:
            raise SemanticChoiceError("cast_hand_spell_for_suspend_cost target continuation is malformed")
        allowed_target_keys = {"targets", "action_id", "action", "choice_schema"}
        unknown = sorted(set(response) - allowed_target_keys)
        if unknown or "targets" not in response:
            raise SemanticChoiceError(f"Target step requires 'targets'; unknown={unknown!r}")
        actor = str(eff["_choice_actor"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and actor not in active_seats:
            raise SemanticChoiceError("cast_hand_spell_for_suspend_cost actor is no longer active")
        targets = _normalize_targets(response["targets"])
        return intent_completion(
            intent=SuspendCostHandCastIntent(
                actor=actor,
                source_ref=str(eff.get("_source_ref") or ""),
                stack_ref=str(eff.get("_stack_ref") or eff.get("_source_ref") or ""),
                chosen_hand_ref=str(eff["_chosen_ref"]),
                expected_logical_object_id=str(eff["_expected_logical"]),
                x_value=eff.get("_x_value"),
                targets=targets,
                payment_response=FrozenMap(thaw_value(eff.get("_payment_response") or {"auto_pay": True})),
            )
        )

    allowed_response_keys = {
        "chosen_ref",
        "x_value",
        "targets",
        "pay",
        "payment_response",
        "action_id",
        "action",
        "choice_schema",
    }
    unknown = sorted(set(response) - allowed_response_keys)
    if unknown:
        raise SemanticChoiceError(f"Unknown response fields: {unknown!r}")

    if set(eff) != _CONTINUATION_CHOOSE_CARD_KEYS:
        raise SemanticChoiceError("cast_hand_spell_for_suspend_cost continuation is malformed")

    actor = str(eff["_choice_actor"])
    active_seats = getattr(query, "active_seats", None)
    if active_seats is not None and actor not in active_seats:
        raise SemanticChoiceError("cast_hand_spell_for_suspend_cost actor is no longer active")
    source_ref = str(eff.get("_source_ref") or "")
    stack_ref = str(eff.get("_stack_ref") or source_ref)
    candidates = eff.get("_candidates")
    if not isinstance(candidates, Mapping):
        raise SemanticChoiceError("cast_hand_spell_for_suspend_cost candidates are malformed")

    raw_ref = response.get("chosen_ref")
    if raw_ref is None or raw_ref == "" or raw_ref == [] or raw_ref == ():
        return intent_completion(
            intent=SuspendCostHandCastIntent(
                actor=actor,
                source_ref=source_ref,
                stack_ref=stack_ref,
                chosen_hand_ref=None,
            )
        )
    if isinstance(raw_ref, str):
        chosen_ref = raw_ref
    elif isinstance(raw_ref, (list, tuple)) and len(raw_ref) == 1 and isinstance(raw_ref[0], str):
        chosen_ref = raw_ref[0]
    else:
        raise SemanticChoiceError(
            f"cast_hand_spell_for_suspend_cost 'chosen_ref' must be a single card ref or None, got {raw_ref!r}"
        )
    if chosen_ref not in candidates:
        raise SemanticChoiceError(
            f"Choice {chosen_ref!r} is not among legal hand suspend candidates"
        )
    meta = candidates[chosen_ref]
    if not isinstance(meta, (list, tuple)) or len(meta) != 3:
        raise SemanticChoiceError("Candidate metadata is malformed")
    _object_id, expected_logical, spec_kind = str(meta[0]), str(meta[1]), str(meta[2])

    card = None
    for candidate in host.state.cards.values():
        if candidate.ref == chosen_ref and candidate.zone == "hand":
            card = candidate
            break
    if card is None or not can_cast_hand_card_for_suspend_cost(host, card, actor=actor):
        raise SemanticChoiceError("Chosen card is no longer an eligible card in your hand with suspend")
    if card.logical_object_id != expected_logical:
        raise SemanticChoiceError("Chosen card changed identity before casting")
    found = suspend_hand_cast_spec(host, card)
    if found is None or found[0] != spec_kind:
        raise SemanticChoiceError("Chosen card's compiled Suspend cost is no longer available")
    raw_x = response.get("x_value")
    if raw_x is not None and (type(raw_x) is not int or raw_x < 1):
        raise SemanticChoiceError("x_value must be a positive integer")
    try:
        requirements = suspend_hand_cast_requirements(found[0], found[1], x_value=raw_x)
    except GameRuleError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if requirements and not host._cost_is_affordable(actor, requirements, spend_context=None):
        raise SemanticChoiceError("Insufficient mana to pay the chosen card's suspend cost")

    raw_pay = response.get("payment_response")
    if isinstance(raw_pay, Mapping):
        payment_response: dict[str, Any] = dict(raw_pay)
    elif response.get("pay") == "auto" or raw_pay is None:
        payment_response = {"auto_pay": True}
    else:
        raise SemanticChoiceError("Unsupported payment_response payload")

    if "targets" in response and response["targets"] is not None:
        return intent_completion(
            intent=SuspendCostHandCastIntent(
                actor=actor,
                source_ref=source_ref,
                stack_ref=stack_ref,
                chosen_hand_ref=chosen_ref,
                expected_logical_object_id=expected_logical,
                x_value=raw_x,
                targets=_normalize_targets(response["targets"]),
                payment_response=FrozenMap(payment_response),
            )
        )

    if _spell_target_schema(host, card) is not None:
        followup = FrozenMap(
            {
                "op": OPERATION,
                "schema_version": VERSION,
                "origin_zone": "hand",
                "alternative_cost": "suspend",
                "timing": "sorcery",
                "source": str(eff.get("source") or "$source"),
                "_choice_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_stage": "choose_targets",
                "_chosen_ref": chosen_ref,
                "_expected_logical": expected_logical,
                "_spec_kind": spec_kind,
                "_x_value": raw_x,
                "_payment_response": FrozenMap(payment_response),
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(followup,))

    return intent_completion(
        intent=SuspendCostHandCastIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            chosen_hand_ref=chosen_ref,
            expected_logical_object_id=expected_logical,
            x_value=raw_x,
            targets=(),
            payment_response=FrozenMap(payment_response),
        )
    )


@dataclass(frozen=True, slots=True)
class SuspendCostHandCastChoiceHandler:
    """Semantic choice handler for casting a hand card paying its Suspend cost."""

    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = VERSION
    family: str = "activated.cast_hand_spell_for_suspend_cost"
    rule_references: tuple[str, ...] = ("118.9", "601.2", "602.2", "702.62a")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "op",
        "schema_version",
        "origin_zone",
        "alternative_cost",
        "timing",
        "source",
        "_choice_actor",
        "_source_ref",
        "_stack_ref",
        "_stage",
        "_candidates",
        "_chosen_ref",
        "_expected_logical",
        "_spec_kind",
        "_x_value",
        "_payment_response",
    )
    private_data: tuple[str, ...] = ("actor_hand", "chosen_hand_ref")
    projected_fields: tuple[str, ...] = (
        "source_ref",
        "controller",
        "alternative_cost",
        "eligible_count",
        "stage",
    )
    mutation_path: tuple[str, ...] = ("zones.hand", "zones.stack")
    replay_fixture: str = "cast-hand-spell-for-suspend-cost"
    test_modules: tuple[str, ...] = ("tests.test_suspend_remaining_owners_e2e",)

    def prepare_with_host(
        self,
        host: Any,
        effect: Mapping[str, Any],
        context: Any,
    ) -> Any:
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_suspend_cost_hand_cast(host, clean, context)

    def complete_with_host(
        self,
        host: Any,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> Any:
        return complete_suspend_cost_hand_cast(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.context import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError(
                "cast_hand_spell_for_suspend_cost requires a live host context"
            )
        return self.prepare_with_host(host, effect, context)

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError(
                "cast_hand_spell_for_suspend_cost requires a live host context"
            )
        return self.complete_with_host(host, continuation, response, query)


CHOICE_HANDLERS: tuple[Any, ...] = (SuspendCostHandCastChoiceHandler(),)


def resolve_suspend_cost_hand_cast(
    host: Any,
    *,
    actor: str,
    source_card_ref: str,
    chosen_hand_ref: str | None = None,
    x_value: int | None = None,
    targets: Any = None,
    payment_response: Mapping[str, Any] | None = None,
    reason: str = OPERATION,
) -> dict[str, Any]:
    """Activate and resolve ``{T}: You may cast a spell with suspend from your hand...``."""
    del reason
    with host.transaction():
        source = _validate_sorcery_activation(host, actor, source_card_ref)
        if chosen_hand_ref is None:
            source.tapped = True
            return _cast_selected_hand_card_for_suspend_cost(
                host,
                actor=actor,
                source_ref=source.ref,
                chosen_hand_ref=None,
                source_card=source,
            )
        payload = _cast_selected_hand_card_for_suspend_cost(
            host,
            actor=actor,
            source_ref=source.ref,
            chosen_hand_ref=chosen_hand_ref,
            x_value=x_value,
            targets=targets,
            payment_response=payment_response,
            source_card=source,
        )
        source.tapped = True
        return payload


__all__ = [
    "ALTERNATIVE_COST_MARKER",
    "CHOICE_HANDLERS",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "EVENT_CODE",
    "HANDLER_ID",
    "INTENT_TYPES",
    "MECHANIC",
    "OPERATION",
    "OPS",
    "TEMPLATE",
    "VERSION",
    "SuspendCostHandCastChoiceHandler",
    "SuspendCostHandCastIntent",
    "bind_suspend_cost_hand_cast_effect",
    "can_cast_hand_card_for_suspend_cost",
    "compiled_variable_suspend_spec",
    "complete_suspend_cost_hand_cast",
    "decode_suspend_cost_hand_cast",
    "eligible_hand_suspend_cast_cards",
    "execute_suspend_cost_hand_cast_intent",
    "is_suspend_cost_hand_cast_program",
    "prepare_suspend_cost_hand_cast",
    "resolve_suspend_cost_hand_cast",
    "sorcery_tap_cost_schema",
    "suspend_cost_hand_cast_effect",
    "suspend_cost_hand_cast_node_capabilities",
    "suspend_cost_hand_cast_runtime_dependencies",
    "suspend_hand_cast_requirements",
    "suspend_hand_cast_spec",
]
