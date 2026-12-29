"""Neutral runtime and capability helper for optional target exile + source control donation.

CR 110.2, 115.1, 400.7, 603.3d, 608.2b, 608.2h, 611.2a, 613.1b, 613.7, 614.1, 701.13, 800.4a:
"At the beginning of your upkeep, you may exile target <permanent-types>.
If you do, its controller gains control of this <source-type>."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key
from .source_references import source_self_permanent_type


FIELD = "exile_donate_source_version"
VERSION = 1
SPEC_FIELD = "exile_donate_source"
OPERATION = "exile_donate_source"
MECHANIC = "optional-exile-target-donate-source"
TEMPLATE = "upkeep-optional-exile-target-donate-source-v1"

# Reuses existing trusted capabilities across traditional, commander_duel,
# and commander_review. No new capability ID is required.
DEPENDENCIES = (
    "continuous.control.fixed_recipient",
    "continuous.control.fixed_resolution",
    "effect.choice.optional_fixed",
    "permanent.exile.effect",
    "resolution.target_controller_information",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

SUPPORTED_SOURCE_TYPES = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "land",
        "permanent",
        "planeswalker",
    }
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset(
    {"controller", "target", "source", "optional", "source_permanent_type"}
)


@dataclass(frozen=True, slots=True)
class ExileDonateSourceSpec:
    """Closed specification for optional target exile followed by donating the source."""

    controller: str = "$controller"
    target: str = "$target.0"
    source: str = "$source.zone_object"
    optional: bool = True
    source_permanent_type: str = "permanent"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Exile-donate-source controller must be a nonempty string")
        if type(self.target) is not str or self.target != "$target.0":
            raise ValueError("Exile-donate-source target must be '$target.0'")
        if type(self.source) is not str or self.source != "$source.zone_object":
            raise ValueError("Exile-donate-source source must be '$source.zone_object'")
        if type(self.optional) is not bool or self.optional is not True:
            raise ValueError("Exile-donate-source requires optional=True for 'If you do' wording")
        if (
            type(self.source_permanent_type) is not str
            or self.source_permanent_type not in SUPPORTED_SOURCE_TYPES
        ):
            raise ValueError(
                f"Unsupported source permanent type for exile-donate-source: "
                f"{self.source_permanent_type!r}"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "target": self.target,
            "source": self.source,
            "optional": self.optional,
            "source_permanent_type": self.source_permanent_type,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> ExileDonateSourceSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Exile-donate-source spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Exile-donate-source spec has invalid keys")
        return cls(
            controller=data["controller"],
            target=data["target"],
            source=data["source"],
            optional=data["optional"],
            source_permanent_type=data["source_permanent_type"],
        )


@dataclass(frozen=True, slots=True)
class ExileDonateSourceResult:
    """Committed outcome of resolving one exile-donate-source instruction."""

    target_ref: str | None
    target_object_id: str | None
    target_logical_object_id: str | None
    target_owner: str | None
    target_lki_controller: str | None
    destination: str | None
    exiled: bool
    declined: bool
    fizzled: bool
    source_present: bool
    previous_source_controller: str | None
    new_source_controller: str | None
    control_granted: bool
    control_changed: bool


def canonical_source_permanent_type(phrase: str) -> str | None:
    """Map a self-reference descriptor (e.g. 'this enchantment') to a closed permanent type."""
    canonical = source_self_permanent_type(phrase)
    if canonical in SUPPORTED_SOURCE_TYPES:
        return canonical
    return None


def exile_donate_source_effect(
    *,
    controller: str = "$controller",
    target: str = "$target.0",
    source: str = "$source.zone_object",
    optional: bool = True,
    source_permanent_type: str = "permanent",
) -> dict[str, Any]:
    """Build the closed effect dict for an optional exile + source donation instruction."""
    spec = ExileDonateSourceSpec(
        controller=controller,
        target=target,
        source=source,
        optional=optional,
        source_permanent_type=source_permanent_type,
    )
    return {
        "op": "choose_objects",
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_exile_donate_source_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> ExileDonateSourceSpec:
    """Validate and decode one closed exile-donate-source effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Exile-donate-source effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != "choose_objects"
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Exile-donate-source effect has an invalid shape or version")
    spec = ExileDonateSourceSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError(
            "Exile-donate-source effect controller does not match expected controller"
        )
    return spec


def is_closed_target_schema(target_schema: Any) -> bool:
    """Return True iff ``target_schema`` is one mandatory single battlefield permanent target."""
    from ..compiler.direct_target import DirectPermanentTargetSpec

    if not isinstance(target_schema, Mapping):
        return False
    raw = thaw_value(target_schema)
    if not isinstance(raw, Mapping):
        return False
    if raw.get("up_to"):
        return False
    if type(raw.get("count")) is not int or raw.get("count") != 1:
        return False
    if raw.get("zones") != ["battlefield"] or raw.get("categories") != ["permanent"]:
        return False
    try:
        DirectPermanentTargetSpec.from_target_schema(raw)
    except (TypeError, ValueError, KeyError):
        return False
    return True


def exile_donate_source_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/schema match this owner exactly."""
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not is_closed_target_schema(target_schema)
    ):
        return ()
    try:
        parse_exile_donate_source_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    return event == "step.begin" and active_zone == "battlefield"


def exile_donate_source_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    has_marker = contains_nested_key((effects, handlers), FIELD)
    if not has_marker and MECHANIC not in (getattr(program, "coverage", ()) or ()):
        return ()
    required = exile_donate_source_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Exile-donate-source requires its exact single-target battlefield step trigger program"
        )
    if not deps:
        return required
    return required


def _resolve_source_identity(
    *,
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
) -> tuple[str | None, str | None, str | None]:
    if source_card is not None:
        oid = (
            source_object_id
            if source_object_id is not None
            else getattr(source_card, "object_id", None)
        )
        lid = (
            source_logical_object_id
            if source_logical_object_id is not None
            else getattr(source_card, "logical_object_id", None)
        )
        ref = getattr(source_card, "ref", None)
        return oid, lid, ref
    return source_object_id, source_logical_object_id, None


def _live_source_card(
    host: Any,
    *,
    source_object_id: str | None,
    source_logical_object_id: str | None,
) -> Any | None:
    if not source_object_id or not source_logical_object_id:
        return None
    card = host.state.cards.get(source_object_id)
    if (
        card is None
        or card.zone != "battlefield"
        or card.phased_out
        or card.logical_object_id != source_logical_object_id
    ):
        return None
    return card


def _effective_characteristics(host: Any, card: Any) -> tuple[set[str], set[str], set[str], str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types, subtypes, supertypes = host._type_parts(type_line)
    controller = str(data.get("controller", card.controller))
    return (
        {str(t).casefold() for t in card_types},
        {str(s).casefold() for s in subtypes},
        {str(sup).casefold() for sup in supertypes},
        controller,
    )


def _card_matches_target_schema(
    host: Any,
    card: Any,
    target_schema: Mapping[str, Any],
    *,
    actor: str,
    source_object_id: str | None,
    source_logical_object_id: str | None,
) -> bool:
    """Revalidate that a live battlefield permanent still matches the target schema."""
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    raw = thaw_value(target_schema)
    if not isinstance(raw, Mapping):
        return False
    if raw.get("exclude_source"):
        if source_logical_object_id and card.logical_object_id == source_logical_object_id:
            return False
        if source_object_id and card.object_id == source_object_id:
            return False
    card_types, subtypes, supertypes, controller = _effective_characteristics(host, card)
    relation = raw.get("controller_relation")
    if relation == "you" and controller != actor:
        return False
    if relation == "opponent" and controller == actor:
        return False
    types_any = raw.get("types_any")
    if types_any and not card_types.intersection(str(t).casefold() for t in types_any):
        return False
    types_all = raw.get("types_all")
    if types_all and not all(str(t).casefold() in card_types for t in types_all):
        return False
    types_none = raw.get("types_none")
    if types_none and card_types.intersection(str(t).casefold() for t in types_none):
        return False
    subtypes_any = raw.get("subtypes_any")
    if subtypes_any and not subtypes.intersection(str(s).casefold() for s in subtypes_any):
        return False
    subtypes_none = raw.get("subtypes_none")
    if subtypes_none and subtypes.intersection(str(s).casefold() for s in subtypes_none):
        return False
    supertypes_any = raw.get("supertypes_any")
    if supertypes_any and not supertypes.intersection(str(s).casefold() for s in supertypes_any):
        return False
    supertypes_none = raw.get("supertypes_none")
    if supertypes_none and supertypes.intersection(str(s).casefold() for s in supertypes_none):
        return False
    if raw.get("tapped") is True and not getattr(card, "tapped", False):
        return False
    if raw.get("tapped") is False and getattr(card, "tapped", False):
        return False
    return True


def _locate_live_target(
    host: Any,
    *,
    effective_ref: str | None,
    snapshot: Mapping[str, Any] | None,
    target_schema: Mapping[str, Any] | None,
    actor: str,
    source_object_id: str | None,
    source_logical_object_id: str | None,
    stack_item: Any | None = None,
) -> tuple[Any | None, str | None]:
    """Return ``(live_target, effective_ref)`` iff incarnation and legality match."""
    from ..selection.target_query import target_identity_matches_snapshot

    if stack_item is not None:
        item_targets = getattr(stack_item, "targets", ()) or ()
        if not item_targets or item_targets[0] is None:
            return None, None
        effective_ref = item_targets[0]
        if snapshot is None:
            snapshots = (getattr(stack_item, "context", None) or {}).get("target_snapshots", {})
            if isinstance(snapshots, Mapping):
                snapshot = snapshots.get(effective_ref)
    if type(effective_ref) is not str or not effective_ref:
        return None, effective_ref
    if snapshot is not None:
        if not target_identity_matches_snapshot(host, effective_ref, snapshot):
            return None, effective_ref
        card = host.state.cards.get(snapshot.get("object_id"))
    else:
        card = next(
            (entry for entry in host.state.cards.values() if entry.ref == effective_ref),
            None,
        )
    if card is None or card.zone != "battlefield" or card.phased_out or card.ref != effective_ref:
        return None, effective_ref
    if target_schema is not None and not _card_matches_target_schema(
        host,
        card,
        target_schema,
        actor=actor,
        source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
    ):
        return None, effective_ref
    return card, effective_ref


def _fizzle_result(
    *,
    target_ref: str | None,
    source_present: bool,
    previous_source_controller: str | None,
) -> ExileDonateSourceResult:
    return ExileDonateSourceResult(
        target_ref=target_ref,
        target_object_id=None,
        target_logical_object_id=None,
        target_owner=None,
        target_lki_controller=None,
        destination=None,
        exiled=False,
        declined=False,
        fizzled=True,
        source_present=source_present,
        previous_source_controller=previous_source_controller,
        new_source_controller=previous_source_controller,
        control_granted=False,
        control_changed=False,
    )


def _validate_exile_donate_source_request(
    host: Any, effect: Mapping[str, Any], *, actor: str, accept: bool,
    target_schema: Mapping[str, Any] | None, source_card: Any | None,
    source_object_id: str | None, source_logical_object_id: str | None, stack_item: Any | None,
) -> tuple[str, str, str | None]:
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Exile-donate-source requires an active acting player")
    if type(accept) is not bool:
        raise GameRuleError("Exile-donate-source accept flag must be a boolean")
    try:
        spec = parse_exile_donate_source_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve exile-donate-source")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")
    if target_schema is not None and not is_closed_target_schema(target_schema):
        raise GameRuleError("Exile-donate-source target schema is invalid")
    src_oid, src_lid, src_ref = _resolve_source_identity(
        source_card=source_card, source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id,
    )
    if not src_oid or not src_lid:
        raise GameRuleError("Exile-donate-source requires the source permanent identity")
    return src_oid, src_lid, src_ref


def _capture_target_lki_controller(host: Any, live_target: Any, stack_item: Any | None) -> str:
    from ..errors import GameRuleError
    from ..target_controller_information import (
        resolve_target_controller_information, target_controller_reference,
    )

    lki_controller: str | None = None
    if stack_item is not None and (getattr(stack_item, "context", None) or {}).get("target_snapshots"):
        try:
            lki_controller = resolve_target_controller_information(
                host, target_controller_reference(0), stack_item,
            )
        except (TypeError, ValueError, KeyError):
            lki_controller = None
    if lki_controller is None:
        try:
            target_data = host._effective_card_data(live_target)
            lki_controller = str(target_data.get("controller", live_target.controller))
        except (AttributeError, TypeError, ValueError, KeyError) as exc:
            raise GameRuleError("Could not evaluate target permanent's controller") from exc
    return lki_controller


def _donate_source_after_exile(
    host: Any, *, actor: str, exile_result: Any, lki_controller: str,
    prev_source_controller: str | None, src_oid: str, src_lid: str, src_ref: str | None,
    stack_item: Any | None, reason: str,
) -> ExileDonateSourceResult:
    from ..continuous_effect_model import ContinuousEffectDuration
    from ..continuous_effect_state import ResolutionEffectSource
    from ..control_effects import ControlEffectError, gain_control_of_refs
    from ..errors import GameRuleError

    # Re-check source incarnation after exile; if source left or blinked, donation is a clean no-op.
    source_after = _live_source_card(host, source_object_id=src_oid, source_logical_object_id=src_lid)
    control_granted = False
    new_source_controller = source_after.controller if source_after is not None else None
    if exile_result.exiled and source_after is not None and lki_controller is not None:
        stack_ref = (getattr(stack_item, "ref", None) if stack_item is not None else None) or f"effect:{reason}:{src_ref or src_oid}"
        resolution_source = ResolutionEffectSource(stack_ref=str(stack_ref), object_id=src_oid, logical_object_id=src_lid)
        try:
            committed = gain_control_of_refs(
                host, actor=actor, object_refs=(source_after.ref,), controller=lki_controller,
                duration=ContinuousEffectDuration.ZONE_OBJECT, source=resolution_source, reason=reason,
            )
        except ControlEffectError as exc:
            raise GameRuleError(str(exc)) from exc
        control_granted = bool(committed)
        new_source_controller = source_after.controller
    control_changed = (
        source_after is not None and prev_source_controller is not None
        and new_source_controller != prev_source_controller
    )
    return ExileDonateSourceResult(
        target_ref=exile_result.object_ref, target_object_id=exile_result.object_id,
        target_logical_object_id=exile_result.logical_object_id, target_owner=exile_result.owner,
        target_lki_controller=lki_controller, destination=exile_result.destination,
        exiled=exile_result.exiled, declined=False, fizzled=False,
        source_present=source_after is not None, previous_source_controller=prev_source_controller,
        new_source_controller=new_source_controller, control_granted=control_granted,
        control_changed=control_changed,
    )


def resolve_exile_donate_source(
    host: Any, effect: Mapping[str, Any], *, actor: str, accept: bool,
    target_ref: str | None = None, target_schema: Mapping[str, Any] | None = None,
    target_snapshot: Mapping[str, Any] | None = None, source_card: Any | None = None,
    source_object_id: str | None = None, source_logical_object_id: str | None = None,
    stack_item: Any | None = None, reason: str = OPERATION,
    exile_replacement_selections: Sequence[str | Mapping[str, Any]] = (),
) -> ExileDonateSourceResult:
    """Resolve one optional target exile + Layer 2 source control donation effect.

    Guarantees:
    - Malformed specs, wrong actor, or non-boolean ``accept`` fail closed with
      ``GameRuleError`` BEFORE any state mutation.
    - Target identity (incarnation + redirection via ``stack_item.targets[0]``) and
      ``target_schema`` legality are revalidated BEFORE optional choice or exile (CR 608.2b).
      If the target left, phased out, blinked, or became illegal -> clean fizzle, no state change.
    - Decline (``accept=False``) -> target stays on battlefield, source control unchanged.
    - Accept (``accept=True``):
      - Captures target's effective / LKI controller BEFORE exiling (CR 608.2h / 400.7).
        In multiplayer, the LKI controller (NOT necessarily the owner!) receives control.
      - Uses canonical ``exile_permanent`` (respects destination replacement effects).
      - Only if the target was actually exiled (``result.exiled``) does the ``If you do``
        clause donate the source permanent.
      - If source already left the battlefield (or changed incarnation), the target remains
        exiled and the control change is a clean no-op.
      - Uses canonical ``gain_control_of_refs`` with ``ContinuousEffectDuration.ZONE_OBJECT``
        (Layer 2 continuous effect, proper timestamp ordering, CR 800.4a eliminated-seat no-op).
    """
    from ..errors import GameRuleError
    from ..permanent_exile import PermanentExileError, exile_permanent

    src_oid, src_lid, src_ref = _validate_exile_donate_source_request(
        host, effect, actor=actor, accept=accept, target_schema=target_schema,
        source_card=source_card, source_object_id=source_object_id,
        source_logical_object_id=source_logical_object_id, stack_item=stack_item,
    )
    source_before = _live_source_card(host, source_object_id=src_oid, source_logical_object_id=src_lid)
    prev_source_controller = source_before.controller if source_before is not None else None
    live_target, effective_target_ref = _locate_live_target(
        host, effective_ref=target_ref, snapshot=target_snapshot, target_schema=target_schema,
        actor=actor, source_object_id=src_oid, source_logical_object_id=src_lid, stack_item=stack_item,
    )
    if live_target is None:
        return _fizzle_result(target_ref=effective_target_ref, source_present=source_before is not None,
                              previous_source_controller=prev_source_controller)
    if not accept:
        return ExileDonateSourceResult(
            target_ref=live_target.ref, target_object_id=live_target.object_id,
            target_logical_object_id=live_target.logical_object_id, target_owner=live_target.owner,
            target_lki_controller=None, destination=None, exiled=False, declined=True, fizzled=False,
            source_present=source_before is not None, previous_source_controller=prev_source_controller,
            new_source_controller=prev_source_controller, control_granted=False, control_changed=False,
        )
    # CR 608.2h / 400.7: capture effective/LKI controller BEFORE the target leaves the battlefield.
    lki_controller = _capture_target_lki_controller(host, live_target, stack_item)
    try:
        exile_result = exile_permanent(
            host, live_target.ref, actor=actor, reason=reason,
            replacement_selections=exile_replacement_selections,
        )
    except PermanentExileError as exc:
        raise GameRuleError(str(exc)) from exc
    return _donate_source_after_exile(
        host, actor=actor, exile_result=exile_result, lki_controller=lki_controller,
        prev_source_controller=prev_source_controller, src_oid=src_oid, src_lid=src_lid,
        src_ref=src_ref, stack_item=stack_item, reason=reason,
    )


def prepare_exile_donate_source(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the optional yes/no choice to exile the announced target for semantic dispatch."""
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        parse_exile_donate_source_effect(effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    targets = getattr(context, "targets", ()) or ()
    target_ref = targets[0] if targets else None
    if not target_ref or context.source is None:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="no legal target or source permanent",
        )
    return requested_preparation(
        prompt="Exile the targeted permanent? If you do, its controller gains control of this permanent.",
        choice=ScalarChoice(
            field_name="accept",
            legal_values=(False, True),
            value_type="boolean",
        ),
        public_context=FrozenMap(
            {
                "stack": context.stack_ref,
                "operation": effect["op"],
                "target": target_ref,
            }
        ),
        continuation_effect=FrozenMap(
            {
                **dict(effect),
                "_choice_actor": context.actor,
                "_stack_label": context.stack_label,
                "_target_ref": target_ref,
                "_target_schema": getattr(context, "target_schema", None),
                "_source_object_id": getattr(context.source, "object_id", None),
                "_source_logical_object_id": getattr(context.source, "logical_object_id", None),
            }
        ),
    )


def complete_exile_donate_source(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the controller's boolean choice and emit the atomic domain resolution intent."""
    from ..semantic_choices.model import (
        SemanticChoiceCompletion,
        SemanticChoiceError,
        intent_completion,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    expected_keys = {
        "op",
        FIELD,
        SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_target_ref",
        "_target_schema",
        "_source_object_id",
        "_source_logical_object_id",
    }
    if set(effect) != expected_keys:
        raise SemanticChoiceError("Exile-donate-source continuation is malformed")
    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("Exile-donate-source actor is no longer active")
    parse_exile_donate_source_effect(
        {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]},
        expected_controller="$controller",
    )
    accept = response.get("accept")
    if type(accept) is not bool:
        raise SemanticChoiceError("Exile-donate-source response must include boolean 'accept'")
    if not accept:
        return SemanticChoiceCompletion()
    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "accept": True,
        "target_ref": effect["_target_ref"],
        "target_schema": thaw_value(effect["_target_schema"]),
        "source_object_id": effect["_source_object_id"],
        "source_logical_object_id": effect["_source_logical_object_id"],
    }
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect=domain_effect,
            reason=effect["_stack_label"],
        ),
    )


__all__ = [
    "DEPENDENCIES",
    "ExileDonateSourceResult",
    "ExileDonateSourceSpec",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "SUPPORTED_SOURCE_TYPES",
    "TEMPLATE",
    "VERSION",
    "canonical_source_permanent_type",
    "complete_exile_donate_source",
    "exile_donate_source_effect",
    "exile_donate_source_node_capabilities",
    "exile_donate_source_runtime_dependencies",
    "is_closed_target_schema",
    "parse_exile_donate_source_effect",
    "prepare_exile_donate_source",
    "resolve_exile_donate_source",
]
