"""Neutral runtime and validation owner for ETB mill N, optionally return a typed milled card to hand, else add counters to self.

CR 122.1, 400.2, 404.1, 608.2c, 614.1, 701.13:
"When this creature enters, mill <N> cards. You may put a/an <card_type> card from among
the cards milled this way into your hand. If you don't, put <M> <counter_name> counter(s)
on this creature."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..counter_names import normalized_counter_name
from ..counter_placement import place_counters_on_refs
from ..milling import MillRequest, current_public_milled_cards, mill_cards
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_transition_model import PUBLIC_ZONES
from .committed_mill_cards import PUBLIC_MILLED_CARDS_CAPABILITY
from .committed_quantity_followups import CommittedQuantityFollowup
from .effect_shape_walkers import contains_nested_key


FIELD = "etb_mill_return_type_or_counter_version"
VERSION = 1
SPEC_FIELD = "etb_mill_return_type_or_counter"
OPERATION = "etb_mill_return_type_or_counter"
MECHANIC = "etb-mill-return-type-or-counter"
TEMPLATE = "etb-mill-return-type-or-counter-v1"
HANDLER_ID = "choice.mill.etb-mill-return-type-or-counter.v1"

# Reuses existing trusted capabilities only (0 new capabilities).
DEPENDENCIES: tuple[str, ...] = (
    "zone.mill.fixed",
    PUBLIC_MILLED_CARDS_CAPABILITY,
    "zone.change.destination_replacement",
    "counter.producer.fixed_effect",
)
CORE_MECHANICS: tuple[str, ...] = ("cr-122-counters", "cr-701-13-mill", MECHANIC)
ALLOWED_CARD_TYPES = frozenset({
    "artifact", "battle", "creature", "enchantment",
    "instant", "kindred", "land", "planeswalker", "sorcery",
})

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({
    "controller", "mill_count", "card_type",
    "counter_name", "counter_amount", "selected_destination",
})
_SUPPORTED_ENTRY_EVENTS = frozenset({"permanent.enter", "permanent.enter.self"})
_SUPPORTED_ENTRY_VARIANTS = frozenset({None, "self", "source_enters"})
_SELF_ENTRY_CONDITION = {"field": "card", "op": "eq", "value": "$source.ref"}
_VALID_SNAPSHOT_KEYS = frozenset({"ref", "object_id", "logical_object_id", "zone", "zone_change_counter"})
_RUNTIME_STRIP_KEYS = frozenset({
    "_stage", "_choice_actor", "_source_ref", "_eligible_cards", "_stack_ref", "_runtime_source",
    "selected_ref", "source_ref", "stack_item",
    "mill_replacement_selections", "hand_replacement_selections", "counter_replacement_selections",
})


@dataclass(frozen=True, slots=True)
class EtbMillReturnTypeOrCounterSpec:
    """Closed spec for milling N, optionally returning one typed card to hand, else adding counters to self."""

    controller: str = "$controller"
    mill_count: int = 3
    card_type: str = "creature"
    counter_name: str = "+1/+1"
    counter_amount: int = 1
    selected_destination: str = "hand"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Controller must be a nonempty string")
        if type(self.mill_count) is not int or self.mill_count < 1:
            raise ValueError("mill_count must be an integer >= 1")
        if type(self.card_type) is not str or self.card_type not in ALLOWED_CARD_TYPES:
            raise ValueError(f"Unsupported card_type: {self.card_type!r}")
        if type(self.counter_name) is not str:
            raise ValueError("counter_name must be a string")
        canonical = normalized_counter_name(self.counter_name)
        if not canonical or canonical != self.counter_name:
            raise ValueError(f"counter_name must be canonical and nonempty: {self.counter_name!r}")
        if type(self.counter_amount) is not int or self.counter_amount < 1:
            raise ValueError("counter_amount must be an integer >= 1")
        if self.selected_destination != "hand":
            raise ValueError(f"Unsupported selected_destination: {self.selected_destination!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller, "mill_count": self.mill_count, "card_type": self.card_type,
            "counter_name": self.counter_name, "counter_amount": self.counter_amount,
            "selected_destination": self.selected_destination,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> EtbMillReturnTypeOrCounterSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("ETB mill-return-type-or-counter spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("ETB mill-return-type-or-counter spec has invalid keys")
        return cls(**{k: data[k] for k in _ALLOWED_SPEC_KEYS})


@dataclass(frozen=True, slots=True)
class EtbMillReturnTypeOrCounterResult:
    """Committed outcome of resolving one ETB mill-return-type-or-counter instruction."""

    milled_refs: tuple[str, ...]
    eligible_refs: tuple[str, ...]
    returned_ref: str | None
    returned_destination: str | None
    counter_added: int
    short_library: bool


def etb_mill_return_type_or_counter_effect(
    *,
    mill_count: int = 3,
    card_type: str = "creature",
    counter_name: str = "+1/+1",
    counter_amount: int = 1,
    controller: str = "$controller",
) -> dict[str, Any]:
    """Build the closed effect dict for an ETB mill-return-type-or-counter instruction."""
    spec = EtbMillReturnTypeOrCounterSpec(
        controller=controller,
        mill_count=mill_count,
        card_type=card_type.strip().casefold() if type(card_type) is str else card_type,
        counter_name=normalized_counter_name(counter_name) if type(counter_name) is str else counter_name,
        counter_amount=counter_amount,
        selected_destination="hand",
    )
    return {"op": OPERATION, FIELD: VERSION, SPEC_FIELD: spec.to_dict()}


def _clean_base_effect(effect: Mapping[str, Any]) -> dict[str, Any]:
    return {k: thaw_value(v) for k, v in effect.items() if k not in _RUNTIME_STRIP_KEYS}


def parse_etb_mill_return_type_or_counter_effect(
    effect: Any, *, expected_controller: str | None = None,
) -> EtbMillReturnTypeOrCounterSpec:
    """Validate and decode one closed ETB mill-return-type-or-counter effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("ETB mill-return-type-or-counter effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping) or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION or type(raw.get(FIELD)) is not int or raw.get(FIELD) != VERSION
    ):
        raise ValueError("ETB mill-return-type-or-counter effect has an invalid shape or version")
    spec = EtbMillReturnTypeOrCounterSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("ETB mill-return-type-or-counter controller does not match expected controller")
    return spec


def etb_mill_return_type_or_counter_node_capabilities(effects: Any, target_schema: Any) -> tuple[str, ...]:
    """Return required existing capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_etb_mill_return_type_or_counter_effect(effects[0], expected_controller="$controller")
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
    if getattr(program, "event", None) not in _SUPPORTED_ENTRY_EVENTS:
        return False
    if getattr(program, "active_zone", None) != "battlefield":
        return False
    if getattr(program, "variant", None) not in _SUPPORTED_ENTRY_VARIANTS:
        return False
    cond = getattr(program, "event_condition", None)
    if cond is not None and (not isinstance(cond, Mapping) or dict(thaw_value(cond)) != _SELF_ENTRY_CONDITION):
        return False
    return True


def etb_mill_return_type_or_counter_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required existing runtime capabilities for a matching program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = etb_mill_return_type_or_counter_node_capabilities(effects, getattr(program, "target_schema", None))
    if not required or not _program_shape_valid(program):
        raise ValueError("ETB mill-return-type-or-counter requires an exact untargeted battlefield ETB trigger program")
    return required


def is_closed_etb_mill_return_type_or_counter_program(program: Any) -> bool:
    """Return True iff ``program`` is a closed, valid program for this owner."""
    try:
        return bool(etb_mill_return_type_or_counter_runtime_dependencies(program))
    except (TypeError, ValueError, KeyError):
        return False


def _card_matches_type(host: Any, card: Any, card_type: str) -> bool:
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    return card_type in types


def _find_live_source(host: Any, source_ref: str | None) -> Any | None:
    if source_ref is None:
        return None
    for card in host.state.cards.values():
        if card.ref == source_ref:
            return card if card.zone == "battlefield" else None
    return None


def _snapshot_card(card: Any) -> dict[str, Any]:
    return {
        "ref": str(card.ref), "object_id": str(card.object_id),
        "logical_object_id": str(card.logical_object_id),
        "zone": str(card.zone), "zone_change_counter": int(card.zone_change_counter),
    }


def _live_eligible_from_snapshots(host: Any, raw_rows: Any, card_type: str) -> list[tuple[Any, dict[str, Any]]]:
    if not isinstance(raw_rows, (list, tuple)):
        raise ValueError("Eligible milled card snapshots must be a sequence")
    live: list[tuple[Any, dict[str, Any]]] = []
    seen_refs: set[str] = set()
    for entry in raw_rows:
        row = thaw_value(entry) if isinstance(entry, Mapping) else None
        if not isinstance(row, Mapping) or set(row) != _VALID_SNAPSHOT_KEYS:
            raise ValueError("Eligible milled card snapshot has invalid keys")
        ref, oid, lid, zone, zcc = row["ref"], row["object_id"], row["logical_object_id"], row["zone"], row["zone_change_counter"]
        if (
            type(ref) is not str or not ref or ref in seen_refs
            or type(oid) is not str or not oid or type(lid) is not str or not lid
            or type(zone) is not str or zone not in PUBLIC_ZONES or type(zcc) is not int or zcc < 1
        ):
            raise ValueError("Eligible milled card snapshot has invalid field values")
        seen_refs.add(ref)
        card = host.state.cards.get(oid)
        if (
            card is None or card.ref != ref or card.logical_object_id != lid or card.zone != zone
            or card.zone_change_counter != zcc or getattr(card, "face_down", False)
            or card.zone not in PUBLIC_ZONES or not _card_matches_type(host, card, card_type)
        ):
            continue
        live.append((card, _snapshot_card(card)))
    return live


def _validate_inputs(
    host: Any, effect: Mapping[str, Any], *, actor: str,
    source_ref: str | None, selected_ref: str | None, stack_item: Any | None,
) -> EtbMillReturnTypeOrCounterSpec:
    from ..errors import GameRuleError

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("ETB mill-return-type-or-counter requires an active acting player")
    if actor not in host.state.players:
        raise GameRuleError("Acting player has no player state")
    try:
        spec = parse_etb_mill_return_type_or_counter_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if (actor if spec.controller == "$controller" else spec.controller) != actor:
        raise GameRuleError("Only the controlling player may resolve ETB mill-return-type-or-counter")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")
    if source_ref is not None and (type(source_ref) is not str or not source_ref.strip()):
        raise GameRuleError("source_ref must be a nonempty string when provided")
    if selected_ref is not None and (type(selected_ref) is not str or not selected_ref.strip()):
        raise GameRuleError("selected_ref must be a nonempty string when provided")
    return spec


def _apply_return_or_counter(
    host: Any, spec: EtbMillReturnTypeOrCounterSpec, *, actor: str,
    eligible_by_ref: Mapping[str, Any], selected_ref: str | None, source_ref: str | None,
    reason: str, hand_replacement_selections: Sequence[Any], counter_replacement_selections: Sequence[Any],
) -> tuple[str | None, str | None, int, list[str]]:
    from ..errors import GameRuleError
    from ..zone_transitions import ZoneTransitionOwner

    if selected_ref is not None:
        if selected_ref not in eligible_by_ref:
            raise GameRuleError(f"Selected card {selected_ref!r} is not an eligible {spec.card_type} card milled this way")
        chosen = eligible_by_ref[selected_ref]
        ZoneTransitionOwner(host).move_cards_simultaneously(
            [(chosen.object_id, "hand")], reason=reason, log=False,
            replacement_selections=tuple(hand_replacement_selections),
        )
        return chosen.ref, host.state.cards[chosen.object_id].zone, 0, []
    source_card = _find_live_source(host, source_ref)
    if source_card is None:
        return None, None, 0, []
    results = place_counters_on_refs(
        host, actor=actor, object_refs=(source_card.ref,), counter_name=spec.counter_name,
        amount=spec.counter_amount, selections=tuple(counter_replacement_selections),
        reason=reason, source_ref=source_card.ref, effect_generated=True,
    )
    return None, None, sum(int(entry.placed) for entry in results), [source_card.object_id]


def _log_outcome(
    host: Any, spec: EtbMillReturnTypeOrCounterSpec, *, actor: str, milled_count: int,
    eligible_count: int, returned_ref: str | None, returned_destination: str | None,
    counter_added: int, reason: str, changed_objects: list[str], prefix: str,
) -> None:
    tail = (
        f" and put {returned_ref} into {returned_destination}."
        if returned_ref is not None
        else f" and added {counter_added} {spec.counter_name} counter(s)."
    )
    host._log(
        actor, "mill.return_or_counter", prefix + tail,
        {
            "player": actor, "milled_count": milled_count, "eligible_count": eligible_count,
            "card_type": spec.card_type, "returned_ref": returned_ref,
            "returned_destination": returned_destination, "counter_name": spec.counter_name,
            "counter_added": counter_added, "reason": reason,
        },
        importance=1, changed_objects=changed_objects, changed_players=[actor],
    )


def _resolve_mill_stage(
    host: Any, spec: EtbMillReturnTypeOrCounterSpec, base_effect: Mapping[str, Any], *,
    actor: str, source_ref: str | None, reason: str,
    mill_replacement_selections: Sequence[Any], counter_replacement_selections: Sequence[Any],
) -> CommittedQuantityFollowup:
    mill_result = mill_cards(
        host, MillRequest(actor=actor, player=actor, count=spec.mill_count, reason=reason),
        replacement_selections=mill_replacement_selections,
    )
    public_cards = current_public_milled_cards(host, mill_result)
    eligible = tuple(c for c in public_cards if _card_matches_type(host, c, spec.card_type))
    if not eligible:
        _, _, counter_added, extra = _apply_return_or_counter(
            host, spec, actor=actor, eligible_by_ref={}, selected_ref=None, source_ref=source_ref,
            reason=reason, hand_replacement_selections=(),
            counter_replacement_selections=counter_replacement_selections,
        )
        _log_outcome(
            host, spec, actor=actor, milled_count=len(mill_result.refs), eligible_count=0,
            returned_ref=None, returned_destination=None, counter_added=counter_added, reason=reason,
            changed_objects=[c.object_id for c in public_cards] + extra,
            prefix=f"{actor} milled {len(mill_result.refs)} card(s)",
        )
        return CommittedQuantityFollowup(())
    host._log(
        actor, "mill.return_or_counter.milled",
        f"{actor} milled {len(mill_result.refs)} card(s); {len(eligible)} eligible {spec.card_type} card(s).",
        {"player": actor, "milled_count": len(mill_result.refs), "eligible_count": len(eligible),
         "card_type": spec.card_type, "reason": reason},
        importance=1, changed_objects=[c.object_id for c in public_cards], changed_players=[actor],
    )
    return CommittedQuantityFollowup((FrozenMap({
        **base_effect, "_stage": "choose", "_choice_actor": actor,
        "_source_ref": source_ref or "", "_eligible_cards": tuple(_snapshot_card(c) for c in eligible),
    }),))


def _collect_eligible_for_stage(
    host: Any, spec: EtbMillReturnTypeOrCounterSpec, effect: Mapping[str, Any], *,
    stage: str | None, actor: str, reason: str, mill_replacement_selections: Sequence[Any],
) -> tuple[tuple[str, ...], dict[str, Any], list[str]]:
    from ..errors import GameRuleError

    if stage == "commit":
        try:
            pairs = _live_eligible_from_snapshots(host, effect.get("_eligible_cards", ()), spec.card_type)
        except (TypeError, ValueError, KeyError) as exc:
            raise GameRuleError(str(exc)) from exc
        return (), {card.ref: card for card, _ in pairs}, []
    mill_result = mill_cards(
        host, MillRequest(actor=actor, player=actor, count=spec.mill_count, reason=reason),
        replacement_selections=mill_replacement_selections,
    )
    public_cards = current_public_milled_cards(host, mill_result)
    eligible = {c.ref: c for c in public_cards if _card_matches_type(host, c, spec.card_type)}
    return mill_result.refs, eligible, [c.object_id for c in public_cards]


def resolve_etb_mill_return_type_or_counter(
    host: Any, effect: Mapping[str, Any], *, actor: str,
    source_ref: str | None = None, selected_ref: str | None = None, reason: str = OPERATION,
    stack_item: Any | None = None, mill_replacement_selections: Sequence[Any] = (),
    hand_replacement_selections: Sequence[Any] = (), counter_replacement_selections: Sequence[Any] = (),
) -> EtbMillReturnTypeOrCounterResult | CommittedQuantityFollowup:
    """Resolve ETB mill N, optional typed milled return to hand, else counters on self."""
    from ..errors import GameRuleError

    if not isinstance(effect, Mapping):
        raise GameRuleError("ETB mill-return-type-or-counter effect must be a mapping")
    stage = effect.get("_stage")
    if stage not in (None, "mill", "commit"):
        raise GameRuleError(f"Unsupported ETB mill-return-type-or-counter stage: {stage!r}")
    base_effect = _clean_base_effect(effect)
    effective_source = source_ref if source_ref is not None else (str(effect.get("_source_ref") or "") or None)
    effective_selected = selected_ref if selected_ref is not None else effect.get("selected_ref")
    spec = _validate_inputs(
        host, base_effect, actor=actor, source_ref=effective_source,
        selected_ref=effective_selected, stack_item=stack_item,
    )
    if stage == "mill":
        if effective_selected is not None:
            raise GameRuleError("Cannot supply selected_ref during mill stage")
        return _resolve_mill_stage(
            host, spec, base_effect, actor=actor, source_ref=effective_source, reason=reason,
            mill_replacement_selections=mill_replacement_selections,
            counter_replacement_selections=counter_replacement_selections,
        )
    milled_refs, eligible_by_ref, changed_base = _collect_eligible_for_stage(
        host, spec, effect, stage=stage, actor=actor, reason=reason,
        mill_replacement_selections=mill_replacement_selections,
    )
    returned_ref, returned_dest, counter_added, extra = _apply_return_or_counter(
        host, spec, actor=actor, eligible_by_ref=eligible_by_ref,
        selected_ref=effective_selected, source_ref=effective_source, reason=reason,
        hand_replacement_selections=hand_replacement_selections,
        counter_replacement_selections=counter_replacement_selections,
    )
    prefix = f"{actor} milled {len(milled_refs)} card(s)" if stage is None else f"{actor} resolved milled {spec.card_type} choice"
    _log_outcome(
        host, spec, actor=actor, milled_count=len(milled_refs), eligible_count=len(eligible_by_ref),
        returned_ref=returned_ref, returned_destination=returned_dest, counter_added=counter_added,
        reason=reason, changed_objects=changed_base + extra, prefix=prefix,
    )
    return EtbMillReturnTypeOrCounterResult(
        milled_refs=milled_refs, eligible_refs=tuple(eligible_by_ref), returned_ref=returned_ref,
        returned_destination=returned_dest, counter_added=counter_added,
        short_library=(stage is None and len(milled_refs) < spec.mill_count),
    )


def prepare_etb_mill_return_type_or_counter_choice(host: Any, effect: Mapping[str, Any], context: Any) -> Any:
    """2-step non-mutating preparation: step 1 dispatches mill intent; step 2 offers optional return."""
    from ..semantic_choices.model import ObjectChoice, SemanticChoiceError, automatic_preparation, requested_preparation
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    if not isinstance(effect, Mapping):
        raise SemanticChoiceError("ETB mill-return-type-or-counter effect must be a mapping")
    stage = effect.get("_stage")
    if stage not in (None, "mill", "choose"):
        raise SemanticChoiceError(f"Unsupported choice stage: {stage!r}")
    base_effect = _clean_base_effect(effect)
    try:
        spec = parse_etb_mill_return_type_or_counter_effect(base_effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    controller = str(getattr(context, "stack_controller", "") or getattr(context, "actor", "") or "")
    responder = str(getattr(context, "actor", "") or controller)
    if not controller or controller not in host.active_seats or controller not in host.state.players:
        raise SemanticChoiceError("ETB mill-return-type-or-counter requires an active controller")
    if responder != controller:
        raise SemanticChoiceError("Only the controlling player may respond to ETB mill-return-type-or-counter")
    source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
    stack_ref = str(getattr(context, "stack_ref", "") or "")
    if not stack_ref or not any(item.ref == stack_ref for item in host.state.stack):
        raise SemanticChoiceError("ETB mill-return-type-or-counter requires a live resolving stack ability")
    if stage in (None, "mill"):
        return automatic_preparation(
            reason="Mill cards before offering optional typed return choice.",
            continuation_effect=FrozenMap(effect),
            intent=DomainEffectIntent(
                operation=OPERATION, actor=controller,
                effect={**base_effect, "_stage": "mill", "_source_ref": source_ref}, reason=OPERATION,
            ),
            committed_effects_from_result=0,
        )
    choice_actor = str(effect.get("_choice_actor") or "")
    if choice_actor != responder:
        raise SemanticChoiceError("Saved choice actor does not match responder")
    try:
        live_pairs = _live_eligible_from_snapshots(host, effect.get("_eligible_cards"), spec.card_type)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if not live_pairs:
        return automatic_preparation(
            reason="No eligible milled card remains; place counter(s) on source.",
            continuation_effect=FrozenMap(effect),
            intent=DomainEffectIntent(
                operation=OPERATION, actor=choice_actor,
                effect={**base_effect, "_stage": "commit", "_source_ref": source_ref, "_eligible_cards": (), "selected_ref": None},
                reason=OPERATION,
            ),
        )
    live_refs = tuple(card.ref for card, _ in live_pairs)
    live_zones = tuple(dict.fromkeys(card.zone for card, _ in live_pairs))
    continuation_effect = FrozenMap({
        **base_effect, "_stage": "choose", "_choice_actor": choice_actor,
        "_source_ref": source_ref, "_eligible_cards": tuple(row for _, row in live_pairs), "_stack_ref": stack_ref,
    })
    return requested_preparation(
        prompt=(
            f"You may put a {spec.card_type} card milled this way into your hand. "
            f"If you don't, put {spec.counter_amount} {spec.counter_name} counter(s) on this permanent."
        ),
        choice=ObjectChoice(
            field_name="selected_ref", legal_refs=live_refs, zones=live_zones,
            minimum=0, maximum=1, optional=True, visibility="public",
        ),
        public_context=FrozenMap({
            "operation": OPERATION, "card_type": spec.card_type, "source_ref": source_ref,
            "counter_name": spec.counter_name, "counter_amount": spec.counter_amount,
        }),
        continuation_effect=continuation_effect,
    )


def _decode_optional_selected_ref(raw_selected: Any) -> str | None:
    from ..semantic_choices.model import SemanticChoiceError

    if raw_selected is None or raw_selected == "":
        return None
    if type(raw_selected) is str:
        return raw_selected
    if isinstance(raw_selected, (list, tuple)):
        if len(raw_selected) == 0:
            return None
        if len(raw_selected) == 1 and type(raw_selected[0]) is str and raw_selected[0]:
            return raw_selected[0]
    raise SemanticChoiceError("selected_ref must be omitted, empty, or one card ref")


def complete_etb_mill_return_type_or_counter_choice(
    host: Any, continuation: Any, response: Mapping[str, Any], query: Any,
) -> Any:
    """Validate optional typed milled card choice and emit the commit intent."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    if not isinstance(response, Mapping):
        raise SemanticChoiceError("ETB mill-return-type-or-counter response must be a mapping")
    eff = continuation.effect
    actor = str(eff["_choice_actor"])
    active_seats = getattr(query, "active_seats", None)
    if active_seats is not None and actor not in active_seats:
        raise SemanticChoiceError("ETB mill-return-type-or-counter actor is no longer active")
    base_effect = _clean_base_effect(eff)
    try:
        spec = parse_etb_mill_return_type_or_counter_effect(base_effect)
        live_pairs = _live_eligible_from_snapshots(host, eff.get("_eligible_cards"), spec.card_type)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    selected_ref = _decode_optional_selected_ref(response.get("selected_ref"))
    if selected_ref is not None and selected_ref not in {card.ref for card, _ in live_pairs}:
        raise SemanticChoiceError("Selected card is not an eligible milled card")
    return intent_completion(
        intent=DomainEffectIntent(
            operation=OPERATION, actor=actor,
            effect={
                **base_effect, "_stage": "commit", "_source_ref": str(eff.get("_source_ref") or ""),
                "_eligible_cards": tuple(row for _, row in live_pairs), "selected_ref": selected_ref,
            },
            reason=OPERATION,
        )
    )


@dataclass(frozen=True, slots=True)
class EtbMillReturnTypeOrCounterChoiceHandler:
    """Semantic choice handler for the 2-step ETB mill-then-choice flow."""

    operation: str = OPERATION
    handler_id: str = HANDLER_ID
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 400.2", "CR 404.1", "CR 608.2c", "CR 614.1", "CR 701.13")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "op", FIELD, SPEC_FIELD, "_stage", "_choice_actor", "_source_ref", "_eligible_cards", "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", OPERATION)
    replay_fixture: str = MECHANIC
    test_modules: tuple[str, ...] = ("tests.test_etb_mill_return_type_or_counter",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        return prepare_etb_mill_return_type_or_counter_choice(host, effect, context)

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        return complete_etb_mill_return_type_or_counter_choice(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.context import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("ETB mill-return-type-or-counter choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("ETB mill-return-type-or-counter choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


__all__ = [
    "ALLOWED_CARD_TYPES", "CORE_MECHANICS", "DEPENDENCIES",
    "EtbMillReturnTypeOrCounterChoiceHandler", "EtbMillReturnTypeOrCounterResult",
    "EtbMillReturnTypeOrCounterSpec", "FIELD", "HANDLER_ID", "MECHANIC", "OPERATION",
    "SPEC_FIELD", "TEMPLATE", "VERSION",
    "complete_etb_mill_return_type_or_counter_choice", "etb_mill_return_type_or_counter_effect",
    "etb_mill_return_type_or_counter_node_capabilities", "etb_mill_return_type_or_counter_runtime_dependencies",
    "is_closed_etb_mill_return_type_or_counter_program", "parse_etb_mill_return_type_or_counter_effect",
    "prepare_etb_mill_return_type_or_counter_choice", "resolve_etb_mill_return_type_or_counter",
]
