"""Neutral runtime and capability owner for cast-entry cycling graveyard batch return.

CR 115.1, 400.3, 400.7, 603.4, 608.2b, 608.2c, 614.1a, 702.29:
"When this creature enters, if you cast it, return any number of target permanent cards
with cycling abilities from your graveyard to the battlefield."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_model import ContinuousObjectIdentity
from ..replacement.immutable import FrozenMap, thaw_value
from ..source_entry_cast_information import (
    EntryCastInformation,
    SOURCE_ENTRY_CAST_CAPABILITY,
    SOURCE_ENTRY_CAST_COVERAGE,
    SOURCE_ENTRY_CAST_INFORMATION_FIELD,
    source_entry_cast_condition,
    validate_source_entry_cast_condition,
)
from .effect_shape_walkers import contains_nested_key


FIELD = "cycling_gy_batch_return_version"
VERSION = 1
SPEC_FIELD = "cycling_gy_batch_return"
OPERATION = "return_cycling_permanent_cards_from_graveyard"
CAPABILITY = "target.graveyard.any_number_cycling_permanents_return_battlefield"
MECHANIC = "cycling-graveyard-batch-return"
TEMPLATE = "cast-entry-any-number-cycling-permanent-gy-return-v1"

DEPENDENCIES = (
    CAPABILITY,
    SOURCE_ENTRY_CAST_CAPABILITY,
    "target.revalidate_resolution",
    "zone.change.destination_replacement",
)

PERMANENT_CARD_TYPES = frozenset({
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
})
_ORDERED_PERMANENT_CARD_TYPES = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
)
_FRONT_FACE_LAYOUTS = frozenset({
    "transform",
    "modal_dfc",
    "meld",
    "adventure",
    "reversible_card",
})
_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({
    "controller",
    "require_cast",
    "destination",
    "owner_relation",
    "min_targets",
})


@dataclass(frozen=True, slots=True)
class CyclingGyBatchReturnSpec:
    """Closed specification for returning any number of cycling permanent cards from own graveyard."""

    controller: str = "$controller"
    require_cast: bool = True
    destination: str = "battlefield"
    owner_relation: str = "you"
    min_targets: int = 0

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Cycling graveyard batch return controller must be a nonempty string")
        if type(self.require_cast) is not bool:
            raise ValueError("Cycling graveyard batch return require_cast flag must be a boolean")
        if self.destination != "battlefield":
            raise ValueError(
                f"Unsupported destination for cycling graveyard batch return: {self.destination!r}"
            )
        if self.owner_relation != "you":
            raise ValueError(
                f"Unsupported owner_relation for cycling graveyard batch return: {self.owner_relation!r}"
            )
        if type(self.min_targets) is not int or self.min_targets != 0:
            raise ValueError("Cycling graveyard batch return requires min_targets=0")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "require_cast": self.require_cast,
            "destination": self.destination,
            "owner_relation": self.owner_relation,
            "min_targets": self.min_targets,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> CyclingGyBatchReturnSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Cycling graveyard batch return spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Cycling graveyard batch return spec has invalid keys")
        return cls(
            controller=data["controller"],
            require_cast=data["require_cast"],
            destination=data["destination"],
            owner_relation=data["owner_relation"],
            min_targets=data["min_targets"],
        )


@dataclass(frozen=True, slots=True)
class CyclingGyBatchReturnResult:
    """Committed outcome of resolving one cycling graveyard batch return instruction."""

    returned_refs: tuple[str, ...]
    fizzled_refs: tuple[str, ...]
    skipped_refs: tuple[str, ...]
    destination_by_ref: dict[str, str]
    skipped_not_cast: bool
    all_targets_fizzled: bool


def cycling_gy_batch_return_target_schema() -> dict[str, Any]:
    """Return the closed target schema for any number of cycling permanent cards in own graveyard."""
    return {
        "zones": ["graveyard"],
        "categories": ["card"],
        "owner_relation": "you",
        "types_any": list(_ORDERED_PERMANENT_CARD_TYPES),
        "has_cycling_ability": True,
        "min_count": 0,
        "max_count": None,
    }


def cycling_gy_batch_return_effect(
    *,
    controller: str = "$controller",
    require_cast: bool = True,
) -> dict[str, Any]:
    """Build the closed effect dict for a cycling graveyard batch return instruction."""
    spec = CyclingGyBatchReturnSpec(controller=controller, require_cast=require_cast)
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_cycling_gy_batch_return_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> CyclingGyBatchReturnSpec:
    """Validate and decode one closed cycling graveyard batch return effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Cycling graveyard batch return effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Cycling graveyard batch return effect has an invalid shape or version")
    spec = CyclingGyBatchReturnSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError(
            "Cycling graveyard batch return controller does not match expected controller"
        )
    return spec


def cycling_gy_batch_return_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects and target_schema match this owner exactly."""
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(target_schema, Mapping)
    ):
        return ()
    try:
        spec = parse_cycling_gy_batch_return_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    if thaw_value(target_schema) != cycling_gy_batch_return_target_schema():
        return ()
    if spec.require_cast:
        return DEPENDENCIES
    return tuple(cap for cap in DEPENDENCIES if cap != SOURCE_ENTRY_CAST_CAPABILITY)


def _program_shape_valid(program: Any, spec: CyclingGyBatchReturnSpec) -> bool:
    if (
        getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    if event != "permanent.enter.self" or active_zone != "battlefield":
        return False
    condition = getattr(program, "event_condition", None)
    coverage = getattr(program, "coverage", ()) or ()
    if spec.require_cast:
        try:
            validate_source_entry_cast_condition(condition)
        except (TypeError, ValueError):
            return False
        if thaw_value(condition) != source_entry_cast_condition():
            return False
        return (
            SOURCE_ENTRY_CAST_COVERAGE in coverage
            and "intervening_condition" in coverage
        )
    return condition is None


def cycling_gy_batch_return_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = cycling_gy_batch_return_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required:
        raise ValueError(
            "Cycling graveyard batch return requires its exact effect and target schema"
        )
    spec = parse_cycling_gy_batch_return_effect(effects[0], expected_controller="$controller")
    if not _program_shape_valid(program, spec):
        raise ValueError(
            "Cycling graveyard batch return requires its exact self-entry cast trigger program"
        )
    return required


def _card_record(host_or_query: Any, card: Any) -> Any | None:
    getter = getattr(host_or_query, "card_record", None)
    if callable(getter):
        try:
            return getter(card)
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
    engine = getattr(host_or_query, "engine", None)
    if engine is not None:
        eg = getattr(engine, "card_record", None)
        if callable(eg):
            try:
                return eg(card)
            except (AttributeError, KeyError, TypeError, ValueError):
                return None
    return None


def _effective_data(host_or_query: Any, card: Any) -> Mapping[str, Any]:
    getter = getattr(host_or_query, "_effective_card_data", None)
    if callable(getter):
        try:
            data = getter(card)
            if isinstance(data, Mapping):
                return data
        except (AttributeError, KeyError, TypeError, ValueError):
            pass
    rec = _card_record(host_or_query, card)
    if rec is not None:
        return {
            "type_line": getattr(rec, "type_line", "") or "",
            "keywords": getattr(rec, "keywords", ()) or (),
            "layout": getattr(rec, "layout", "") or "",
        }
    return {}


def _front_type_line(type_line: str, layout: str) -> str:
    if " // " in type_line and layout.casefold() in _FRONT_FACE_LAYOUTS:
        return type_line.split(" // ", 1)[0]
    return type_line


def _extract_card_types(host_or_query: Any, card: Any) -> set[str]:
    eff = _effective_data(host_or_query, card)
    raw_type_line = str(eff.get("type_line") or getattr(card, "type_line", "") or "")
    layout = str(eff.get("layout") or "")
    if not layout:
        rec = _card_record(host_or_query, card)
        layout = str(getattr(rec, "layout", "") or "") if rec is not None else ""
    type_line = _front_type_line(raw_type_line, layout)
    if not type_line.strip():
        raw_types = getattr(card, "types", ()) or ()
        return {str(t).casefold() for t in raw_types if t}
    type_parts = getattr(host_or_query, "_type_parts", None)
    if callable(type_parts):
        try:
            return {str(t).casefold() for t in type_parts(type_line)[0] if t}
        except (AttributeError, KeyError, TypeError, ValueError):
            pass
    main_side = type_line.split("—", 1)[0].split(" // ", 1)[0]
    tokens = {tok.casefold() for tok in main_side.split() if tok}
    return tokens & (PERMANENT_CARD_TYPES | {"instant", "sorcery", "kindred"})


def is_permanent_card(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has at least one permanent card type (CR 110.4a)."""
    if card is None:
        return False
    if getattr(card, "object_kind", "card") != "card":
        return False
    return bool(_extract_card_types(host_or_query, card) & PERMANENT_CARD_TYPES)


def _is_cycling_keyword(value: Any) -> bool:
    return isinstance(value, str) and value.strip().casefold().endswith("cycling")


def _keywords_have_cycling(raw_keywords: Any) -> bool:
    if isinstance(raw_keywords, str):
        return _is_cycling_keyword(raw_keywords)
    if isinstance(raw_keywords, (list, tuple, set, frozenset)):
        return any(_is_cycling_keyword(kw) for kw in raw_keywords if kw)
    return False


def _ability_entry_has_cycling(entry: Any) -> bool:
    if isinstance(entry, str):
        return _is_cycling_keyword(entry)
    if isinstance(entry, Mapping):
        if entry.get("has_cycling") is True:
            return True
        if _is_cycling_keyword(entry.get("keyword")):
            return True
        if _is_cycling_keyword(entry.get("kind")) or _is_cycling_keyword(entry.get("ability_kind")):
            return True
        if _keywords_have_cycling(entry.get("keywords")):
            return True
        return False
    if _is_cycling_keyword(getattr(entry, "keyword", None)):
        return True
    if _is_cycling_keyword(getattr(entry, "kind", None)):
        return True
    if _keywords_have_cycling(getattr(entry, "keywords", None)):
        return True
    return False


def _abilities_have_cycling(raw_abilities: Any) -> bool:
    if raw_abilities is None:
        return False
    if isinstance(raw_abilities, Mapping):
        return any(_ability_entry_has_cycling(val) for val in raw_abilities.values())
    if isinstance(raw_abilities, (list, tuple, set, frozenset)):
        return any(_ability_entry_has_cycling(entry) for entry in raw_abilities)
    return False


def card_has_cycling_ability(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has any cycling ability (CR 702.29, incl. basic landcycling/typecycling).

    Inspects compiled card / CardDatabase metadata only (no runtime oracle_text parsing):
    1. Explicit ``annotations["has_cycling"] is True`` (for synthetic test doubles).
    2. Keywords or compiled abilities from ``annotations``.
    3. Keywords or compiled abilities from effective card data.
    4. Direct ``keywords`` / ``abilities`` attributes on ``card`` or its ``CardRecord``.
    """
    if card is None:
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("has_cycling") is True:
            return True
        if _keywords_have_cycling(ann.get("keywords")):
            return True
        if _abilities_have_cycling(ann.get("abilities")):
            return True
    eff = _effective_data(host_or_query, card)
    if _keywords_have_cycling(eff.get("keywords")):
        return True
    if _abilities_have_cycling(eff.get("abilities")):
        return True
    if _keywords_have_cycling(getattr(card, "keywords", None)):
        return True
    if _abilities_have_cycling(getattr(card, "abilities", None)):
        return True
    rec = _card_record(host_or_query, card)
    if rec is not None:
        if _keywords_have_cycling(getattr(rec, "keywords", None)):
            return True
        if _abilities_have_cycling(getattr(rec, "abilities", None)):
            return True
    return False


def _is_legal_gy_cycling_permanent_card(
    host: Any,
    card: Any,
    *,
    owner: str,
) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "graveyard":
        return False
    if getattr(card, "owner", None) != owner:
        return False
    pstate = host.state.players.get(owner)
    if pstate is None or card.object_id not in pstate.zones.get("graveyard", ()):
        return False
    if not is_permanent_card(host, card):
        return False
    return card_has_cycling_ability(host, card)


def eligible_cycling_permanent_graveyard_cards(
    host: Any,
    *,
    owner: str,
) -> tuple[Any, ...]:
    """Return legal cycling permanent cards currently in ``owner``'s graveyard."""
    pstate = host.state.players.get(owner)
    if pstate is None:
        return ()
    eligible: list[Any] = []
    seen: set[str] = set()
    for oid in pstate.zones.get("graveyard", ()):
        card = host.state.cards.get(oid)
        if card is None or card.ref in seen:
            continue
        if _is_legal_gy_cycling_permanent_card(host, card, owner=owner):
            seen.add(card.ref)
            eligible.append(card)
    eligible.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(eligible)


def _card_by_ref(host: Any, ref: str) -> Any | None:
    for card in host.state.cards.values():
        if getattr(card, "ref", None) == ref:
            return card
    return None


def _resolve_source_identity(
    *,
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
) -> tuple[str | None, str | None]:
    if source_card is not None:
        oid = source_object_id if source_object_id is not None else getattr(source_card, "object_id", None)
        lid = (
            source_logical_object_id
            if source_logical_object_id is not None
            else getattr(source_card, "logical_object_id", None)
        )
        return oid, lid
    return source_object_id, source_logical_object_id


def _selections_for_ref(
    selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None,
    ref: str,
) -> tuple[Any, ...]:
    if selections is None:
        return ()
    if isinstance(selections, Mapping):
        entry = selections.get(ref)
        return tuple(entry) if entry else ()
    if isinstance(selections, Sequence) and not isinstance(selections, (str, bytes)):
        return tuple(selections)
    raise ValueError("Replacement selections must be a mapping or sequence")


def _normalize_target_refs(target_refs: Any) -> tuple[str, ...]:
    if not isinstance(target_refs, (list, tuple)):
        raise ValueError("Target refs must be a list or tuple of card references")
    seen: set[str] = set()
    normalized: list[str] = []
    for ref in target_refs:
        if type(ref) is not str or not ref.strip():
            raise ValueError("Each target ref must be a nonempty string")
        if ref in seen:
            raise ValueError(f"Duplicate target ref is not permitted: {ref!r}")
        seen.add(ref)
        normalized.append(ref)
    return tuple(normalized)


def _normalize_snapshot(
    snapshot: Mapping[str, str] | Sequence[tuple[str, str]] | None,
) -> dict[str, str] | None:
    if snapshot is None:
        return None
    if isinstance(snapshot, Mapping):
        out: dict[str, str] = {}
        for ref, lid in snapshot.items():
            if type(ref) is not str or not ref or type(lid) is not str or not lid:
                raise ValueError("Announcement snapshot entries must be nonempty string pairs")
            out[ref] = lid
        return out
    if isinstance(snapshot, (list, tuple)):
        out = {}
        for entry in snapshot:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                raise ValueError("Announcement snapshot entries must be (ref, logical_object_id) pairs")
            ref, lid = entry
            if type(ref) is not str or not ref or type(lid) is not str or not lid:
                raise ValueError("Announcement snapshot entries must be nonempty string pairs")
            if ref in out:
                raise ValueError(f"Duplicate announcement snapshot ref: {ref!r}")
            out[ref] = lid
        return out
    raise ValueError("Announcement snapshot must be a mapping or sequence of pairs")


def _extract_entry_cast_info(
    *,
    entry_cast_information: Mapping[str, Any] | EntryCastInformation | None,
    stack_item: Any | None,
) -> Any:
    if entry_cast_information is not None:
        return entry_cast_information
    if stack_item is not None:
        ctx = getattr(stack_item, "context", None)
        if isinstance(ctx, Mapping) and SOURCE_ENTRY_CAST_INFORMATION_FIELD in ctx:
            return ctx[SOURCE_ENTRY_CAST_INFORMATION_FIELD]
    return None


def resolve_cycling_gy_batch_return(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    target_refs: Sequence[str] = (),
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
    entry_cast_information: Mapping[str, Any] | EntryCastInformation | None = None,
    announcement_snapshot: Mapping[str, str] | Sequence[tuple[str, str]] | None = None,
    allow_partial_fizzle: bool = False,
    reason: str = OPERATION,
    stack_item: Any | None = None,
    replacement_selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None = None,
) -> CyclingGyBatchReturnResult:
    """Resolve returning 0..N targeted cycling permanent cards from ``actor``'s graveyard.

    Guarantees:
    - Wrong actor, malformed effect, mismatched stack controller, duplicate/invalid target
      refs, and missing cast receipt (when ``require_cast=True``) fail closed with
      ``GameRuleError`` BEFORE any mutation.
    - Intervening-if ``if you cast it`` (CR 603.4): if the entering source was not cast by
      ``actor`` (e.g., reanimated, blinked, token copy, or cast by another player), returns
      a clean no-op with ``skipped_not_cast=True``.
    - Zero targets is legal and returns a clean no-op.
    - Direct validation (default) rejects non-permanent cards with cycling, permanent cards
      without cycling, opponent graveyard cards, and non-graveyard cards BEFORE any mutation.
    - Resolution revalidation (``announcement_snapshot`` or ``allow_partial_fizzle=True``):
      checks each announced target against its original ``logical_object_id`` (CR 400.7) and
      current legality; fizzles illegal targets individually and returns remaining legal
      targets (CR 608.2b). If all announced targets fizzle, returns no cards cleanly.
    - Uses canonical ``host.move_card(..., "battlefield", controller=actor, putting_player=actor,
      semantic_events=True, replacement_selections=...)`` so destination replacement effects
      are preserved.
    """
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats or actor not in host.state.players:
        raise GameRuleError("Cycling graveyard batch return requires an active acting player")

    try:
        spec = parse_cycling_gy_batch_return_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve cycling graveyard batch return")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    try:
        targets = _normalize_target_refs(target_refs)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc

    try:
        snapshot = _normalize_snapshot(announcement_snapshot)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc
    if snapshot is not None and set(snapshot) != set(targets):
        raise GameRuleError("Announcement snapshot keys must match target_refs exactly")

    if spec.require_cast:
        src_oid, src_lid = _resolve_source_identity(
            source_card=source_card,
            source_object_id=source_object_id,
            source_logical_object_id=source_logical_object_id,
        )
        if not src_oid or not src_lid:
            raise GameRuleError("Cast-entry check requires the source permanent incarnation")
        raw_info = _extract_entry_cast_info(
            entry_cast_information=entry_cast_information,
            stack_item=stack_item,
        )
        if raw_info is None:
            raise GameRuleError("Cast-entry check requires explicit entry cast information")
        try:
            info = (
                raw_info
                if isinstance(raw_info, EntryCastInformation)
                else EntryCastInformation.from_dict(raw_info)
            )
            source_identity = ContinuousObjectIdentity(src_oid, src_lid)
            was_cast = info.was_cast_by(actor, source=source_identity)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        if not was_cast:
            return CyclingGyBatchReturnResult(
                returned_refs=(),
                fizzled_refs=(),
                skipped_refs=(),
                destination_by_ref={},
                skipped_not_cast=True,
                all_targets_fizzled=False,
            )

    if not targets:
        return CyclingGyBatchReturnResult(
            returned_refs=(),
            fizzled_refs=(),
            skipped_refs=(),
            destination_by_ref={},
            skipped_not_cast=False,
            all_targets_fizzled=False,
        )

    revalidating = allow_partial_fizzle or snapshot is not None
    legal_cards: list[Any] = []
    fizzled_refs: list[str] = []

    for ref in targets:
        card = _card_by_ref(host, ref)
        if card is None:
            if revalidating:
                fizzled_refs.append(ref)
                continue
            raise GameRuleError(f"Target card reference not found: {ref!r}")
        if snapshot is not None and card.logical_object_id != snapshot[ref]:
            fizzled_refs.append(ref)
            continue
        if not _is_legal_gy_cycling_permanent_card(host, card, owner=actor):
            if revalidating:
                fizzled_refs.append(ref)
                continue
            raise GameRuleError(
                f"Target {ref!r} is not a permanent card with a cycling ability in {actor}'s graveyard"
            )
        legal_cards.append(card)

    if not legal_cards:
        return CyclingGyBatchReturnResult(
            returned_refs=(),
            fizzled_refs=tuple(fizzled_refs),
            skipped_refs=(),
            destination_by_ref={},
            skipped_not_cast=False,
            all_targets_fizzled=True,
        )

    returned_refs: list[str] = []
    skipped_refs: list[str] = []
    destination_by_ref: dict[str, str] = {}
    for card in legal_cards:
        pstate = host.state.players.get(actor)
        if pstate is None or card.object_id not in pstate.zones.get("graveyard", ()):
            skipped_refs.append(card.ref)
            continue
        try:
            card_selections = _selections_for_ref(replacement_selections, card.ref)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        moved = host.move_card(
            card.object_id,
            "battlefield",
            controller=actor,
            putting_player=actor,
            reason=reason,
            semantic_events=True,
            replacement_selections=card_selections,
        )
        destination_by_ref[card.ref] = moved.zone
        if moved.zone == "battlefield":
            returned_refs.append(card.ref)
        else:
            skipped_refs.append(card.ref)

    return CyclingGyBatchReturnResult(
        returned_refs=tuple(returned_refs),
        fizzled_refs=tuple(fizzled_refs),
        skipped_refs=tuple(skipped_refs),
        destination_by_ref=destination_by_ref,
        skipped_not_cast=False,
        all_targets_fizzled=False,
    )


def _choice_candidates(query: Any, *, actor: str) -> tuple[tuple[str, str], ...]:
    rows = query.objects(zones=("graveyard",), owner=actor)
    eligible: list[tuple[str, str]] = []
    for row in rows:
        row_types = {str(t).casefold() for t in getattr(row, "types", ())}
        if not (row_types & PERMANENT_CARD_TYPES):
            continue
        has_cycling = _keywords_have_cycling(getattr(row, "keywords", ()) or ()) or _abilities_have_cycling(
            getattr(row, "abilities", None)
        )
        if not has_cycling:
            continue
        eligible.append((row.ref, row.logical_object_id))
    return tuple(sorted(eligible))


def prepare_cycling_gy_batch_return(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer any-number target selection over cycling permanent cards in controller's graveyard."""
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        parse_cycling_gy_batch_return_effect(effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    candidates = _choice_candidates(context.query, actor=context.actor)
    if not candidates:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="no permanent cards with cycling abilities in graveyard",
        )
    return requested_preparation(
        prompt=(
            "Choose any number of permanent cards with cycling abilities in your graveyard "
            "to return to the battlefield."
        ),
        choice=ObjectChoice(
            field_name="objects",
            legal_refs=tuple(ref for ref, _ in candidates),
            zones=("graveyard",),
            minimum=0,
            maximum=len(candidates),
            optional=True,
            controller_relation="any",
            owner_relation="actor",
        ),
        public_context=FrozenMap({"stack": context.stack_ref, "operation": effect["op"]}),
        continuation_effect=FrozenMap({
            **dict(effect),
            "_choice_actor": context.actor,
            "_stack_label": context.stack_label,
            "_source_object_id": (
                getattr(context.source, "object_id", None) if context.source is not None else None
            ),
            "_source_logical_object_id": (
                getattr(context.source, "logical_object_id", None) if context.source is not None else None
            ),
            "_return_candidates": candidates,
        }),
    )


def complete_cycling_gy_batch_return(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate sealed target selection and emit the atomic domain resolution intent."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    expected_keys = {
        "op",
        FIELD,
        SPEC_FIELD,
        "_choice_actor",
        "_stack_label",
        "_source_object_id",
        "_source_logical_object_id",
        "_return_candidates",
    }
    if set(effect) != expected_keys:
        raise SemanticChoiceError("Cycling graveyard batch return continuation is malformed")
    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("Cycling graveyard batch return actor is no longer active")
    parse_cycling_gy_batch_return_effect(
        {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]},
        expected_controller="$controller",
    )
    current = _choice_candidates(query, actor=actor)
    if thaw_value(effect["_return_candidates"]) != thaw_value(current):
        raise SemanticChoiceError("Cycling graveyard batch return candidates changed")
    selected = response.get("objects", ())
    try:
        refs = _normalize_target_refs(selected)
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc
    by_ref = {ref: lid for ref, lid in current}
    if any(ref not in by_ref for ref in refs):
        raise SemanticChoiceError("Cycling graveyard batch return selection is outside its sealed bounds")
    snapshot = tuple((ref, by_ref[ref]) for ref in refs)
    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "target_refs": refs,
        "announcement_snapshot": snapshot,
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
    "CAPABILITY",
    "CyclingGyBatchReturnResult",
    "CyclingGyBatchReturnSpec",
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "PERMANENT_CARD_TYPES",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "card_has_cycling_ability",
    "complete_cycling_gy_batch_return",
    "cycling_gy_batch_return_effect",
    "cycling_gy_batch_return_node_capabilities",
    "cycling_gy_batch_return_runtime_dependencies",
    "cycling_gy_batch_return_target_schema",
    "eligible_cycling_permanent_graveyard_cards",
    "is_permanent_card",
    "parse_cycling_gy_batch_return_effect",
    "prepare_cycling_gy_batch_return",
    "resolve_cycling_gy_batch_return",
]
