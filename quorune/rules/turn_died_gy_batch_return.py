"""Neutral runtime and capability helper for returning turn-died graveyard batches.

CR 400.7, 404.1, 603.2, 603.5, 608.2c, 614.1a:
"Whenever this creature deals combat damage to a player, you may return to your hand
all creature cards that were put into your graveyard from the battlefield this turn."

Reuses the canonical ``target_graveyard_battlefield_arrival_matches`` predicate over
the authoritative ``card_arrived_graveyard`` turn-history journal and the canonical
``return_graveyard_card_to_owner_hand`` transition pipeline (preserving destination
replacement effects and physical-card / owner-graveyard invariants).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..target_history import target_graveyard_battlefield_arrival_matches
from .effect_shape_walkers import contains_nested_key


FIELD = "turn_died_gy_batch_return_version"
VERSION = 1
SPEC_FIELD = "turn_died_gy_batch_return"
OPERATION = "turn_died_gy_batch_return"
CAPABILITY = "zone.return.own_graveyard_batch_died_this_turn"
MECHANIC = "turn-died-gy-batch-return"
TEMPLATE = "combat-damage-player-turn-died-gy-batch-return-v1"

DEPENDENCIES = (
    CAPABILITY,
    "card.return.own_graveyard_to_owner_hand",
    "zone.change.destination_replacement",
    "effect.choice.optional_fixed",
    "condition.history.fixed_public_query",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
)

SUPPORTED_CARD_TYPES = frozenset({
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
})
SUPPORTED_ORIGINS = frozenset({"battlefield"})
_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "optional", "card_types", "origin"})
_CONTINUATION_KEYS = frozenset({
    "op",
    FIELD,
    SPEC_FIELD,
    "_choice_actor",
    "_stack_label",
    "_source_object_id",
    "_source_logical_object_id",
    "_eligible_refs",
})


def _normalize_card_types(card_types: Any) -> tuple[str, ...]:
    if not isinstance(card_types, (list, tuple)) or not card_types:
        raise ValueError("Turn-died graveyard batch return card_types must be nonempty")
    seen: set[str] = set()
    normalized: list[str] = []
    for raw in card_types:
        if type(raw) is not str or raw != raw.casefold() or raw not in SUPPORTED_CARD_TYPES:
            raise ValueError(f"Unsupported card type for turn-died graveyard batch return: {raw!r}")
        if raw in seen:
            raise ValueError(f"Duplicate card type for turn-died graveyard batch return: {raw!r}")
        seen.add(raw)
        normalized.append(raw)
    ordered = tuple(sorted(normalized))
    if tuple(normalized) != ordered:
        raise ValueError("Turn-died graveyard batch return card_types must be canonically sorted")
    return ordered


@dataclass(frozen=True, slots=True)
class TurnDiedGyBatchReturnSpec:
    """Closed specification for returning a player's turn-died graveyard card batch."""

    controller: str = "$controller"
    optional: bool = True
    card_types: tuple[str, ...] = ("creature",)
    origin: str = "battlefield"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Turn-died graveyard batch return controller must be a nonempty string")
        if type(self.optional) is not bool:
            raise ValueError("Turn-died graveyard batch return optional flag must be a boolean")
        object.__setattr__(self, "card_types", _normalize_card_types(self.card_types))
        if type(self.origin) is not str or self.origin not in SUPPORTED_ORIGINS:
            raise ValueError(f"Unsupported origin for turn-died graveyard batch return: {self.origin!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "optional": self.optional,
            "card_types": list(self.card_types),
            "origin": self.origin,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> TurnDiedGyBatchReturnSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Turn-died graveyard batch return spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Turn-died graveyard batch return spec has invalid keys")
        raw_types = data["card_types"]
        return cls(
            controller=data["controller"],
            optional=data["optional"],
            card_types=tuple(raw_types) if isinstance(raw_types, (list, tuple)) else raw_types,
            origin=data["origin"],
        )


@dataclass(frozen=True, slots=True)
class TurnDiedGyBatchReturnResult:
    """Committed outcome of resolving one turn-died graveyard batch return instruction."""

    actor: str
    eligible_refs: tuple[str, ...]
    returned_refs: tuple[str, ...]
    returned_object_ids: tuple[str, ...]
    redirected_refs: tuple[str, ...]
    declined: bool
    no_eligible: bool
    history_unavailable: bool


def turn_died_gy_batch_return_effect(
    *,
    controller: str = "$controller",
    optional: bool = True,
    card_types: Sequence[str] = ("creature",),
    origin: str = "battlefield",
) -> dict[str, Any]:
    """Build the closed effect dict for a turn-died graveyard batch return instruction."""
    spec = TurnDiedGyBatchReturnSpec(
        controller=controller,
        optional=optional,
        card_types=tuple(card_types),
        origin=origin,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_turn_died_gy_batch_return_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> TurnDiedGyBatchReturnSpec:
    """Validate and decode one closed turn-died graveyard batch return effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Turn-died graveyard batch return effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Turn-died graveyard batch return effect has an invalid shape or version")
    spec = TurnDiedGyBatchReturnSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError(
            "Turn-died graveyard batch return effect controller does not match expected controller"
        )
    return spec


def turn_died_gy_batch_return_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_turn_died_gy_batch_return_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _matches_combat_damage_player_condition(condition: Any) -> bool:
    if not isinstance(condition, Mapping):
        return False
    raw = thaw_value(condition)
    if not isinstance(raw, Mapping) or set(raw) != {"all"}:
        return False
    terms = raw.get("all")
    if not isinstance(terms, (list, tuple)) or len(terms) != 3:
        return False
    has_player_target = False
    has_combat_flag = False
    has_source_incarnation = False
    for term in terms:
        if not isinstance(term, Mapping):
            return False
        field = term.get("field")
        op = term.get("op")
        value = term.get("value")
        if field == "target_kind" and op == "eq" and value == "player":
            has_player_target = True
        elif field == "combat" and op == "truthy" and value is True:
            has_combat_flag = True
        elif (
            field == "source_logical_object_id"
            and op == "eq"
            and value == "$source.logical_object_id"
        ):
            has_source_incarnation = True
        else:
            return False
    return has_player_target and has_combat_flag and has_source_incarnation


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    condition = getattr(program, "event_condition", None)
    return (
        event == "damage.dealt.self"
        and active_zone == "battlefield"
        and _matches_combat_damage_player_condition(condition)
    )


def turn_died_gy_batch_return_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = turn_died_gy_batch_return_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Turn-died graveyard batch return requires its exact untargeted battlefield "
            "combat-damage-to-player trigger program"
        )
    return required


def _history_ready(state: Any) -> tuple[Any, int] | None:
    history = getattr(state, "turn_history", None)
    turn_sequence = getattr(state, "turn_sequence", None)
    if (
        history is None
        or type(turn_sequence) is not int
        or turn_sequence < 0
        or type(getattr(history, "schema_version", None)) is not int
        or history.schema_version != 1
        or getattr(history, "turn_sequence", None) != turn_sequence
        or getattr(history, "arrival_history_version", None) != 1
    ):
        return None
    return history, turn_sequence


def _effective_card_types(host: Any, card: Any) -> frozenset[str]:
    from ..errors import GameRuleError

    try:
        data = host._effective_card_data(card)
        if not isinstance(data, Mapping):
            raise ValueError("Effective card characteristics must be a mapping")
        type_line = str(data.get("type_line") or "")
        card_types = host._type_parts(type_line)[0]
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise GameRuleError("Could not evaluate graveyard card effective types") from exc
    return frozenset(str(value).casefold() for value in card_types)


def eligible_turn_died_gy_cards(
    host: Any,
    *,
    actor: str,
    card_types: Sequence[str] = ("creature",),
) -> tuple[Any, ...] | None:
    """Return physical cards currently in ``actor``'s graveyard put there from the battlefield this turn.

    Returns ``None`` when authoritative current-turn arrival history is unavailable so callers
    never invent historical graveyard arrivals.
    """
    ready = _history_ready(host.state)
    if ready is None:
        return None
    history, turn_sequence = ready
    wanted_types = frozenset(card_types)
    eligible: list[Any] = []
    for card in host.state.cards.values():
        if (
            card.zone != "graveyard"
            or card.owner != actor
            or not bool(getattr(card, "is_card_object", False))
        ):
            continue
        if not target_graveyard_battlefield_arrival_matches(
            history=history,
            turn_sequence=turn_sequence,
            actor=actor,
            card=card,
        ):
            continue
        if not (wanted_types & _effective_card_types(host, card)):
            continue
        eligible.append(card)
    eligible.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(eligible)


def _select_replacements_for_card(
    replacement_selections: Sequence[str | Mapping[str, Any]] | Mapping[str, Sequence[str | Mapping[str, Any]]],
    card: Any,
) -> Sequence[str | Mapping[str, Any]]:
    if isinstance(replacement_selections, Mapping):
        if card.ref in replacement_selections:
            return replacement_selections[card.ref]
        if card.object_id in replacement_selections:
            return replacement_selections[card.object_id]
        return ()
    return replacement_selections


def resolve_turn_died_gy_batch_return(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    accept: bool | None = None,
    source_card: Any | None = None,
    source_object_id: str | None = None,
    source_logical_object_id: str | None = None,
    reason: str = OPERATION,
    replacement_selections: (
        Sequence[str | Mapping[str, Any]]
        | Mapping[str, Sequence[str | Mapping[str, Any]]]
    ) = (),
    stack_item: Any | None = None,
) -> TurnDiedGyBatchReturnResult:
    """Resolve one optional/mandatory turn-died graveyard batch return instruction.

    Guarantees:
    - Wrong actor, malformed effect, invalid ``accept`` type, or mismatched ``stack_item``
      controller fail closed with ``GameRuleError`` BEFORE any state mutation.
    - Missing or mismatched arrival turn history returns a clean no-op with
      ``history_unavailable=True``.
    - Empty eligible set returns a clean no-op with ``no_eligible=True``.
    - Decline (``accept=False`` when ``optional=True``) returns a clean no-op with
      ``declined=True`` and leaves state hash unchanged.
    - Does NOT require the source permanent to still be on the battlefield: if the source
      creature itself died from the battlefield this turn (e.g., simultaneous lethal combat
      damage), it is included in the returned batch.
    - Returns each eligible physical card via canonical
      ``return_graveyard_card_to_owner_hand`` (preserving destination replacements and
      strict own-graveyard / physical-card checks).
    """
    from ..errors import GameRuleError
    from ..return_to_hand import ReturnToHandError, return_graveyard_card_to_owner_hand
    from .graveyard_card_targets import GraveyardReturnScope

    del source_card, source_object_id, source_logical_object_id
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Turn-died graveyard batch return requires an active acting player")
    if accept is not None and type(accept) is not bool:
        raise GameRuleError("Turn-died graveyard batch return decision must be a boolean")

    try:
        spec = parse_turn_died_gy_batch_return_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve turn-died graveyard batch return")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    eligible = eligible_turn_died_gy_cards(host, actor=actor, card_types=spec.card_types)
    if eligible is None:
        return TurnDiedGyBatchReturnResult(
            actor=actor,
            eligible_refs=(),
            returned_refs=(),
            returned_object_ids=(),
            redirected_refs=(),
            declined=False,
            no_eligible=False,
            history_unavailable=True,
        )
    if not eligible:
        return TurnDiedGyBatchReturnResult(
            actor=actor,
            eligible_refs=(),
            returned_refs=(),
            returned_object_ids=(),
            redirected_refs=(),
            declined=False,
            no_eligible=True,
            history_unavailable=False,
        )

    eligible_refs = tuple(card.ref for card in eligible)
    if spec.optional:
        if accept is None:
            raise GameRuleError("Optional turn-died graveyard batch return requires a boolean decision")
        if not accept:
            return TurnDiedGyBatchReturnResult(
                actor=actor,
                eligible_refs=eligible_refs,
                returned_refs=(),
                returned_object_ids=(),
                redirected_refs=(),
                declined=True,
                no_eligible=False,
                history_unavailable=False,
            )
    elif accept is False:
        raise GameRuleError("Mandatory turn-died graveyard batch return cannot be declined")

    returned_refs: list[str] = []
    returned_object_ids: list[str] = []
    redirected_refs: list[str] = []
    for card in eligible:
        card_selections = _select_replacements_for_card(replacement_selections, card)
        try:
            result = return_graveyard_card_to_owner_hand(
                host,
                card.ref,
                actor=actor,
                reason=reason,
                replacement_selections=card_selections,
                scope=GraveyardReturnScope.OWN,
            )
        except ReturnToHandError as exc:
            raise GameRuleError(str(exc)) from exc
        if result is None:
            continue
        if result.returned_to_hand:
            returned_refs.append(result.object_ref)
            returned_object_ids.append(result.object_id)
        else:
            redirected_refs.append(result.object_ref)

    return TurnDiedGyBatchReturnResult(
        actor=actor,
        eligible_refs=eligible_refs,
        returned_refs=tuple(returned_refs),
        returned_object_ids=tuple(returned_object_ids),
        redirected_refs=tuple(redirected_refs),
        declined=False,
        no_eligible=False,
        history_unavailable=False,
    )


def _query_host(query: Any) -> Any | None:
    host = getattr(query, "host", None)
    if host is not None and hasattr(host, "state") and hasattr(host, "_effective_card_data"):
        return host
    if hasattr(query, "state") and hasattr(query, "_effective_card_data"):
        return query
    return None


def _eligible_refs_from_query(
    query: Any,
    *,
    actor: str,
    card_types: Sequence[str],
) -> tuple[str, ...] | None:
    host = _query_host(query)
    if host is not None:
        cards = eligible_turn_died_gy_cards(host, actor=actor, card_types=card_types)
        if cards is None:
            return None
        return tuple(card.ref for card in cards)
    state = getattr(query, "state", None)
    ready = _history_ready(state) if state is not None else None
    if ready is None:
        return None
    history, turn_sequence = ready
    wanted_types = frozenset(card_types)
    rows = query.objects(zones=("graveyard",), owner=actor)
    refs: list[str] = []
    for row in rows:
        card = state.cards.get(row.object_id)
        if card is None or not bool(getattr(card, "is_card_object", False)):
            continue
        if not target_graveyard_battlefield_arrival_matches(
            history=history,
            turn_sequence=turn_sequence,
            actor=actor,
            card=card,
        ):
            continue
        row_types = frozenset(str(value).casefold() for value in row.types)
        if wanted_types & row_types:
            refs.append(row.ref)
    return tuple(sorted(refs))


def prepare_turn_died_gy_batch_return(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the optional all-or-nothing batch return decision when eligible cards exist."""
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        spec = parse_turn_died_gy_batch_return_effect(effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    eligible_refs = _eligible_refs_from_query(
        context.query,
        actor=context.actor,
        card_types=spec.card_types,
    )
    if eligible_refs is None:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="graveyard arrival history unavailable",
        )
    if not eligible_refs:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="no eligible cards put into graveyard from the battlefield this turn",
        )
    source = getattr(context, "source", None)
    source_object_id = getattr(source, "object_id", None) if source is not None else None
    source_logical_object_id = (
        getattr(source, "logical_object_id", None) if source is not None else None
    )
    continuation_payload = {
        **dict(effect),
        "_choice_actor": context.actor,
        "_stack_label": context.stack_label,
        "_source_object_id": source_object_id,
        "_source_logical_object_id": source_logical_object_id,
        "_eligible_refs": eligible_refs,
    }
    if not spec.optional:
        return automatic_preparation(
            continuation_effect=FrozenMap(continuation_payload),
            reason="mandatory batch return",
        )
    count = len(eligible_refs)
    label = "/".join(spec.card_types)
    return requested_preparation(
        prompt=(
            f"Return all {count} {label} card(s) put into your graveyard from the "
            "battlefield this turn to your hand?"
        ),
        choice=ScalarChoice(
            field_name="accept",
            legal_values=(False, True),
            value_type="boolean",
        ),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": effect["op"],
            "eligible_count": count,
        }),
        continuation_effect=FrozenMap(continuation_payload),
    )


def complete_turn_died_gy_batch_return(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the player's sealed accept/decline choice and emit the domain resolution intent."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    if set(effect) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("Turn-died graveyard batch return continuation is malformed")
    actor = effect["_choice_actor"]
    if actor not in query.active_seats:
        raise SemanticChoiceError("Turn-died graveyard batch return actor is no longer active")
    spec = parse_turn_died_gy_batch_return_effect(
        {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]},
        expected_controller="$controller",
    )
    accept = response.get("accept")
    if type(accept) is not bool:
        raise SemanticChoiceError("Turn-died graveyard batch return choice must be a boolean")
    current_refs = _eligible_refs_from_query(query, actor=actor, card_types=spec.card_types)
    if current_refs is None or tuple(thaw_value(effect["_eligible_refs"])) != current_refs:
        raise SemanticChoiceError("Turn-died graveyard batch return candidates changed")
    if not current_refs:
        return SemanticChoiceCompletion()
    if spec.optional and not accept:
        return SemanticChoiceCompletion()
    if not spec.optional and not accept:
        raise SemanticChoiceError("Mandatory turn-died graveyard batch return cannot be declined")
    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "accept": True,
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
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "SUPPORTED_CARD_TYPES",
    "SUPPORTED_ORIGINS",
    "TEMPLATE",
    "TurnDiedGyBatchReturnResult",
    "TurnDiedGyBatchReturnSpec",
    "VERSION",
    "complete_turn_died_gy_batch_return",
    "eligible_turn_died_gy_cards",
    "parse_turn_died_gy_batch_return_effect",
    "prepare_turn_died_gy_batch_return",
    "resolve_turn_died_gy_batch_return",
    "turn_died_gy_batch_return_effect",
    "turn_died_gy_batch_return_node_capabilities",
    "turn_died_gy_batch_return_runtime_dependencies",
]
