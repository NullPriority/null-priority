from __future__ import annotations

"""CR 614.5 / CR 701.44 replacement effects that modify Explore instructions."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from ..entity_models import CardInstance
from ..entry_copy import copiable_oracle_id
from ..rules.entry_explore import FIELD as ENTRY_EXPLORE_FIELD, entry_explore_subject
from .component_registry import RuntimeComponentRegistry, exact_fields
from .context import SemanticNodeError


EXPLORE_TWICE_HANDLER_ID = "replacement.explore.twice.v1"
EXPLORE_TWICE_CAPABILITY = "replacement.explore.twice"
EXPLORE_TWICE_EVENT = "replace"
EXPLORE_APPLIED_REPLACEMENTS_FIELD = "_explore_applied_replacements"
EXPLORE_REPLACEMENT_SUBJECT_FIELD = "_explore_replacement_subject"


def explore_twice_descriptor() -> dict[str, Any]:
    return {
        "handler_id": EXPLORE_TWICE_HANDLER_ID,
        "schema_version": 1,
        "event": EXPLORE_TWICE_EVENT,
        "condition": {"affected_permanent": "controlled_creature"},
        "modification": {"action": "explore_twice"},
    }


@dataclass(frozen=True, slots=True)
class ExploreTwiceReplacementHandler:
    """Replace one controlled creature's explore with two sequential explores (CR 614.5, 701.44)."""

    handler_id: str = EXPLORE_TWICE_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.explore.quantity"
    event: str = EXPLORE_TWICE_EVENT
    rule_references: tuple[str, ...] = ("614.5", "616.1", "701.44a", "701.44b", "701.44c")
    capability_dependencies: tuple[str, ...] = (EXPLORE_TWICE_CAPABILITY,)

    def validate(self, descriptor: Mapping[str, Any]) -> None:
        if not isinstance(descriptor, Mapping):
            raise SemanticNodeError("Explore-twice replacement descriptor must be a mapping")
        exact_fields(
            descriptor,
            {"handler_id", "schema_version", "event", "condition", "modification"},
            field="runtime handler",
        )
        if descriptor["handler_id"] != self.handler_id:
            raise SemanticNodeError("Runtime handler ID does not match explore-twice registry")
        if type(descriptor["schema_version"]) is not int or descriptor["schema_version"] != self.schema_version:
            raise SemanticNodeError(f"Unsupported {self.handler_id} schema version")
        if descriptor["event"] != self.event:
            raise SemanticNodeError(f"{self.handler_id} must handle replace")
        condition = descriptor["condition"]
        if not isinstance(condition, Mapping):
            raise SemanticNodeError("Explore-twice condition must be an object")
        exact_fields(condition, {"affected_permanent"}, field="explore-twice condition")
        if condition["affected_permanent"] != "controlled_creature":
            raise SemanticNodeError("Explore-twice replacement only applies to controlled creatures")
        modification = descriptor["modification"]
        if not isinstance(modification, Mapping):
            raise SemanticNodeError("Explore-twice modification must be an object")
        exact_fields(modification, {"action"}, field="explore-twice modification")
        if modification["action"] != "explore_twice":
            raise SemanticNodeError("Explore-twice replacement action must be 'explore_twice'")


@lru_cache(maxsize=1)
def default_explore_replacement_registry() -> RuntimeComponentRegistry:
    return RuntimeComponentRegistry((ExploreTwiceReplacementHandler(),)).freeze()


def _normalized_applied_ids(effect: Mapping[str, Any]) -> tuple[str, ...]:
    raw = effect.get(EXPLORE_APPLIED_REPLACEMENTS_FIELD)
    if raw is None:
        return ()
    if not isinstance(raw, (list, tuple)) or any(type(v) is not str or not v for v in raw):
        raise SemanticNodeError("Invalid applied explore replacement ledger")
    return tuple(dict.fromkeys(raw))


def _explorer_card_by_ref(host: Any, ref: str) -> CardInstance | None:
    if not ref:
        return None
    for card in host.state.cards.values():
        if card.ref == ref:
            return card
    return None


def _effective_types(host: Any, card: CardInstance) -> tuple[str, ...]:
    data = host._effective_card_data(card)
    type_line = str(data.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    return tuple(sorted({str(value).casefold() for value in card_types if value}))


def _resolve_explorer_facts(
    host: Any,
    effect: Mapping[str, Any],
) -> tuple[str, str, str, tuple[str, ...]] | None:
    """Return ``(controller, ref, logical_object_id, types)`` for an explore instruction."""
    controller = effect.get("player")
    ref = effect.get("card")
    if type(controller) is not str or not controller or type(ref) is not str or not ref:
        return None
    entry = effect.get(ENTRY_EXPLORE_FIELD) or effect.get(EXPLORE_REPLACEMENT_SUBJECT_FIELD)
    if entry is not None:
        try:
            bound_ref, logical_id, bound_types = entry_explore_subject(entry)
        except ValueError as exc:
            raise SemanticNodeError(str(exc)) from exc
        if bound_ref != ref:
            raise SemanticNodeError("Explore replacement subject ref mismatch")
        card = _explorer_card_by_ref(host, ref)
        if (
            card is not None
            and card.zone == "battlefield"
            and not card.phased_out
            and card.logical_object_id == logical_id
        ):
            return controller, ref, logical_id, _effective_types(host, card)
        return controller, ref, logical_id, tuple(sorted({t.casefold() for t in bound_types if t}))
    card = _explorer_card_by_ref(host, ref)
    if card is None or card.zone != "battlefield" or card.phased_out:
        return None
    return controller, card.ref, card.logical_object_id, _effective_types(host, card)


def _active_explore_twice_source_ids(
    host: Any,
    controller: str,
) -> tuple[str, ...]:
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return ()
    active_seats = getattr(host, "active_seats", ())
    if controller not in active_seats:
        return ()
    registry = default_explore_replacement_registry()
    source_fn = getattr(host, "_semantic_event_sources", None)
    candidates: Sequence[Any] = (
        source_fn(zones={"battlefield"})
        if callable(source_fn)
        else tuple(host.state.cards.values())
    )
    matched: list[str] = []
    for source in candidates:
        if (
            source.zone != "battlefield"
            or source.phased_out
            or source.controller != controller
        ):
            continue
        oracle_id = copiable_oracle_id(source)
        if not oracle_id:
            continue
        programs = semantics.runtime_handler_programs_for_oracle(
            oracle_id,
            active_zone="battlefield",
            event=EXPLORE_TWICE_EVENT,
        )
        if not programs:
            continue
        for program in programs:
            if not host.semantic_program_is_current_trusted(program):
                continue
            for descriptor in program.handlers:
                if not isinstance(descriptor, Mapping):
                    continue
                if descriptor.get("handler_id") != EXPLORE_TWICE_HANDLER_ID:
                    continue
                registry.validate(descriptor)
                matched.append(source.logical_object_id)
                break
            else:
                continue
            break
    return tuple(sorted(dict.fromkeys(matched)))


def expand_explore_replacement_effects(
    host: Any,
    effect: Mapping[str, Any],
) -> tuple[dict[str, Any], ...]:
    """Expand an ``explore`` instruction under all active CR 614.5 explore-twice replacements.

    Each distinct trusted source replaces an explore event with two sequential explores,
    recording its ``logical_object_id`` in ``_explore_applied_replacements`` so that it
    never applies more than once to the original event or its modified descendants.
    With ``N`` distinct active sources, one controlled-creature explore expands to ``2**N``
    sequential explore instructions, each carrying the pinned ``entry_explore_subject``
    so a creature leaving the battlefield between explores still resolves via LKI (CR 701.44c).
    """
    if not isinstance(effect, Mapping) or effect.get("op") != "explore":
        return (dict(effect),)
    facts = _resolve_explorer_facts(host, effect)
    if facts is None:
        return (dict(effect),)
    controller, ref, logical_id, types = facts
    if "creature" not in types:
        return (dict(effect),)
    applied = _normalized_applied_ids(effect)
    applied_set = set(applied)
    applicable = tuple(
        source_id
        for source_id in _active_explore_twice_source_ids(host, controller)
        if source_id not in applied_set
    )
    if not applicable:
        return (dict(effect),)
    base: dict[str, Any] = dict(effect)
    # Remove any already-bound entry_explore_subject on expanded copies so
    # stack_effect_binding does not re-attempt creature.enter binding on the
    # sequential follow-up explores; preserve the exact LKI facts under
    # _explore_replacement_subject instead.
    base.pop(ENTRY_EXPLORE_FIELD, None)
    base[EXPLORE_REPLACEMENT_SUBJECT_FIELD] = {
        "reference": ref,
        "logical_object_id": logical_id,
        "types": list(types),
    }
    events: list[dict[str, Any]] = [base]
    for source_id in applicable:
        next_events: list[dict[str, Any]] = []
        for item in events:
            item_applied = (*_normalized_applied_ids(item), source_id)
            updated = {
                **item,
                EXPLORE_APPLIED_REPLACEMENTS_FIELD: list(item_applied),
            }
            next_events.append(dict(updated))
            next_events.append(dict(updated))
        events = next_events
    return tuple(events)


__all__ = [
    "EXPLORE_APPLIED_REPLACEMENTS_FIELD",
    "EXPLORE_REPLACEMENT_SUBJECT_FIELD",
    "EXPLORE_TWICE_CAPABILITY",
    "EXPLORE_TWICE_EVENT",
    "EXPLORE_TWICE_HANDLER_ID",
    "ExploreTwiceReplacementHandler",
    "default_explore_replacement_registry",
    "expand_explore_replacement_effects",
    "explore_twice_descriptor",
]
