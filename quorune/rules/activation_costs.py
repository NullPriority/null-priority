from __future__ import annotations

"""Canonical legality and payment for activation object costs."""

from dataclasses import dataclass, replace
from typing import Any, Mapping, Protocol

from ..object_predicate import ObjectQuerySpec
from ..object_query import object_query_result, query_objects
from ..replacement.immutable import FrozenMap
from ..tap_state import dispatch_tapped_cost_group, set_permanent_tapped
from .casting_additional_costs import fixed_zone_change_cost_candidates
from ..combat_entry_activations import (
    FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND,
)
from ..errors import GameRuleError
from ..zone_trigger_events import cost_transition_kind
from .chosen_type_sacrifice import CHOSEN_TYPE_PRICE, chosen_candidates
from .land_subtype_sacrifice import (
    LAND_SUBTYPE_PAIR_VERSION, land_subtype_pair_candidates, matches_land_subtype_pair,
)


FIXED_TAP_ACTIVATION_COST_KIND = "tap"
COMPOUND_TAP_VERSION = 4


def _tap_query(**scope):
    return ObjectQuerySpec(zones=("battlefield",), controller="$actor", known_to_actor=True, tapped=False, **scope)


TAP_ARTIFACT_OR_CREATURE = _tap_query(types_any=("artifact", "creature"))
TAP_ARTIFACT_CREATURE = _tap_query(types_all=("artifact", "creature"))
TAP_SNOW_LAND = _tap_query(types_all=("land",), supertypes_all=("snow",))
_COMPOUND_TAP_COSTS = (
    (2, TAP_ARTIFACT_OR_CREATURE), (3, TAP_ARTIFACT_CREATURE), (1, TAP_SNOW_LAND),
)
COLORED_TAP_ACTIVATION_CAPABILITY = 'activation.selected_tap.fixed_color'
LEGENDARY_TAP_ACTIVATION_CAPABILITY = 'activation.selected_tap.fixed_legendary'
_FIXED_TAP_FIELDS = frozenset(
    {"schema_version", "kind", "count", "zone", "another", "predicate"}
)
_PERMANENT_CARD_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)


class FixedTapActivationCostError(ValueError):
    """A fixed selected-permanent tap cost is malformed or unpayable."""


class ActivationCostHost(Protocol):
    state: Any

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> Any: ...

    def _resolve_object(self, seat: str, ref: str, **kwargs: Any) -> Any: ...

    def _move_cards_simultaneously(self, changes: Any, **kwargs: Any) -> Any: ...


def pay_counted_zone_change_activation_cost(
    host: ActivationCostHost, *, actor: str, source: Any, choice: Any,
    response: Mapping[str, Any], announced_x: int | None = None,
) -> list[str]:
    """Validate a complete selected cost, then commit one simultaneous zone batch."""
    cost = choice.fixed_zone_change_cost()
    if choice.count_parameter is not None and (type(announced_x) is not int or announced_x < 1):
        raise GameRuleError("The activation lost its positive announced artifact count")
    raw = response.get('cost_cards') or response.get('cost_objects') or []
    if choice.sacrifice_schema_version == CHOSEN_TYPE_PRICE:
        if not isinstance(raw, (tuple, list)) or len(raw) != 1 or raw[0] not in activation_choice_candidates(host, actor, source, choice):
            raise GameRuleError("Sacrifice a controlled creature of the chosen type")
    if choice.sacrifice_schema_version == LAND_SUBTYPE_PAIR_VERSION and not matches_land_subtype_pair(
        raw, land_subtype_pair_candidates(host, actor, cost),
    ):
        raise GameRuleError("Sacrifice two distinct controlled lands that cover both required land subtypes")
    return pay_fixed_zone_change_cost(host, actor=actor, cost=cost, refs=raw,
        response=response, reason='activated ability cost',
        activation_source_ref=source.ref,
        exclude_object_id=source.object_id if choice.another else None,
        expected_count=announced_x if choice.count_parameter is not None else None)


def pay_fixed_zone_change_cost(host, *, actor, cost, refs, response, reason,
        exclude_object_id=None, expected_count=None, activation_source_ref=None):
    """Revalidate and pay a typed object cost through one canonical zone batch."""
    cards = prepare_selected_zone_change_cost(host, actor=actor, cost=cost, refs=refs,
        exclude_object_id=exclude_object_id, required_count=expected_count, activation_source_ref=activation_source_ref)
    from .activation_zone_change_costs import counted_activation_replacement_selections
    selections = counted_activation_replacement_selections(response, tuple(card.ref for card in cards))
    host._move_cards_simultaneously(
        tuple((card.object_id, cost.destination_zone) for card in cards),
        reason=reason, replacement_selections=tuple(selections),
        transition_kinds={card.object_id: cost_transition_kind(cost.log_kind) for card in cards},
    )
    return [card.object_id for card in cards]


def prepare_selected_zone_change_cost(host, *, actor, cost, refs, exclude_object_id=None, required_count=None,
                                      activation_source_ref=None):
    """Resolve the exact fixed or already announced count using the shared cost query."""
    raw = refs
    count = cost.count if cost is not None and required_count is None else required_count
    if (
        cost is None or type(count) is not int or count < 0 or not isinstance(raw, (list, tuple))
        or len(raw) != count or any(type(ref) is not str for ref in raw)
        or len(set(raw)) != len(raw)
    ):
        raise GameRuleError('Activation requires its complete distinct selected cost')
    legal = fixed_zone_change_cost_candidates(host, actor=actor, cost=cost,
        exclude_object_id=exclude_object_id, activation_source_ref=activation_source_ref)
    if any(ref not in legal for ref in raw):
        raise GameRuleError('Activation cost object is stale or ineligible')
    return tuple(host._resolve_object(
        actor, ref, zones={cost.origin_zone},
        controlled_only=cost.origin_zone == 'battlefield',
        owned_only=cost.origin_zone != 'battlefield',
    ) for ref in raw)


@dataclass(frozen=True, slots=True)
class FixedTapActivationCost:
    """Tap a fixed number of untapped controlled permanents matching one query."""

    count: int
    predicate: ObjectQuerySpec
    another: bool = False
    schema_version: int = 1
    kind: str = FIXED_TAP_ACTIVATION_COST_KIND
    zone: str = "battlefield"

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in {1, 2, 3, COMPOUND_TAP_VERSION}:
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost schema version is unsupported"
            )
        if self.kind != FIXED_TAP_ACTIVATION_COST_KIND:
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost kind is unsupported"
            )
        if type(self.count) is not int or self.count < 1:
            raise FixedTapActivationCostError(
                "Fixed tap activation costs require a positive count"
            )
        if self.zone != "battlefield" or type(self.another) is not bool:
            raise FixedTapActivationCostError(
                "Fixed tap activation costs require a closed battlefield choice"
            )
        if not isinstance(self.predicate, ObjectQuerySpec):
            raise FixedTapActivationCostError(
                "Fixed tap activation costs require a typed object query"
            )
        if self.schema_version == COMPOUND_TAP_VERSION:
            if self.another or (self.count, self.predicate) not in _COMPOUND_TAP_COSTS:
                raise FixedTapActivationCostError("A compound tap cost requires its exact count and current query")
            return
        type_axis = self.predicate.types_all
        subtype_axis = self.predicate.subtypes_all
        if self.schema_version == 3:
            if (self.count != 1 or self.another or subtype_axis
                    or type_axis not in ((), ("creature",))
                    or self.predicate.supertypes_all != ("legendary",)):
                raise FixedTapActivationCostError("Legendary tap costs require one legendary permanent or creature")
        elif (len(type_axis) == 1) is (len(subtype_axis) == 1):
            raise FixedTapActivationCostError(
                "Fixed tap activation costs require one type or one subtype"
            )
        if type_axis and type_axis[0] not in _PERMANENT_CARD_TYPES:
            raise FixedTapActivationCostError(
                "Fixed tap activation costs require a permanent card type"
            )
        colors = self.predicate.colors_any if self.schema_version == 2 else ()
        if self.schema_version == 2 and (not colors or not set(colors) <= {'W','U','B','R','G'}):
            raise FixedTapActivationCostError('Colored tap costs require explicit ordinary color alternatives')
        expected = ObjectQuerySpec(
            zones=("battlefield",),
            controller="$actor",
            types_all=type_axis,
            subtypes_all=subtype_axis,
            colors_any=colors,
            supertypes_all=("legendary",) if self.schema_version == 3 else (),
            tapped=False,
            known_to_actor=True,
            exclude_ref="$source" if self.another else None,
        )
        if self.predicate != expected:
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost query is outside the closed family"
            )

    @classmethod
    def from_descriptor(
        cls, value: Mapping[str, Any]
    ) -> "FixedTapActivationCost":
        if not isinstance(value, Mapping) or set(value) != _FIXED_TAP_FIELDS:
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost descriptor fields are closed"
            )
        try:
            predicate = ObjectQuerySpec.from_dict(value["predicate"])
        except (KeyError, TypeError, ValueError) as exc:
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost query is malformed"
            ) from exc
        return cls(
            schema_version=value["schema_version"],
            kind=value["kind"],
            count=value["count"],
            zone=value["zone"],
            another=value["another"],
            predicate=predicate,
        )

    def bound_predicate(self, actor: str, source_ref: str) -> ObjectQuerySpec:
        if type(actor) is not str or not actor or type(source_ref) is not str or not source_ref:
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost identities are required"
            )
        return replace(
            self.predicate,
            controller=actor,
            exclude_ref=source_ref if self.another else None,
        )


@dataclass(frozen=True, slots=True)
class FixedTapCostCandidate:
    object_id: str
    object_ref: str
    logical_object_id: str

    def __post_init__(self) -> None:
        if not all(
            type(value) is str and value
            for value in (self.object_id, self.object_ref, self.logical_object_id)
        ):
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost candidate identity is required"
            )


@dataclass(frozen=True, slots=True)
class FixedTapCostPlan:
    seat: str
    source_object_id: str
    source_logical_object_id: str
    cost: FixedTapActivationCost
    selected: tuple[FixedTapCostCandidate, ...]
    source_zone: str = 'battlefield'

    def __post_init__(self) -> None:
        if self.source_zone not in {'battlefield','hand','graveyard'}:raise FixedTapActivationCostError('Tap-cost source zone is unrepresented')
        if not all(
            type(value) is str and value
            for value in (
                self.seat,
                self.source_object_id,
                self.source_logical_object_id,
            )
        ):
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost plan identity is required"
            )
        if not isinstance(self.cost, FixedTapActivationCost):
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost plan requires a typed cost"
            )
        if not isinstance(self.selected, tuple) or any(
            not isinstance(candidate, FixedTapCostCandidate)
            for candidate in self.selected
        ):
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost plan candidates must be typed"
            )
        if len(self.selected) != self.cost.count:
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost plan has the wrong selection count"
            )
        identities = tuple(candidate.object_id for candidate in self.selected)
        if len(set(identities)) != len(identities):
            raise FixedTapActivationCostError(
                "Fixed tap activation-cost plan candidates must be distinct"
            )


def _fixed_tap_candidates(
    host: ActivationCostHost,
    *,
    actor: str,
    source: Any,
    cost: FixedTapActivationCost,
) -> tuple[FixedTapCostCandidate, ...]:
    rows = []
    for object_id in host.state.players[actor].zones["battlefield"]:
        card = host.state.cards[object_id]
        effective = host._effective_card_data(card)
        rows.append(
            object_query_result(
                card,
                effective,
                type_parts=host._type_parts(
                    str(effective.get("type_line") or "")
                ),
                known_to_actor=True,
                attached_to_ref=None,
            )
        )
    return tuple(
        FixedTapCostCandidate(
            object_id=row.object_id,
            object_ref=row.ref,
            logical_object_id=row.logical_object_id,
        )
        for row in query_objects(
            rows, cost.bound_predicate(actor, source.ref)
        )
    )


def fixed_tap_cost_candidates(
    host: ActivationCostHost,
    *,
    actor: str,
    source: Any,
    cost: FixedTapActivationCost,
) -> tuple[str, ...]:
    """Return the public offer set through the cost's immutable query."""

    return tuple(
        candidate.object_ref
        for candidate in _fixed_tap_candidates(
            host, actor=actor, source=source, cost=cost
        )
    )


def _submitted_cost_refs(
    response: Mapping[str, Any], *, count: int
) -> tuple[str, ...]:
    has_cards = "cost_cards" in response
    has_objects = "cost_objects" in response
    if has_cards and has_objects:
        raise FixedTapActivationCostError(
            "Submit only one activation cost-object field"
        )
    raw = (
        response.get("cost_cards")
        if has_cards
        else response.get("cost_objects") if has_objects else ()
    )
    if (
        not isinstance(raw, (list, tuple))
        or len(raw) != count
        or any(type(value) is not str or not value for value in raw)
    ):
        raise FixedTapActivationCostError(
            f"Activation requires exactly {count} tap-cost object reference(s)"
        )
    values = tuple(raw)
    if len(set(values)) != len(values):
        raise FixedTapActivationCostError(
            "The same object cannot pay a tap cost twice"
        )
    return values


def prepare_fixed_tap_cost(
    host: ActivationCostHost,
    *,
    seat: str,
    source: Any,
    choice: Any,
    response: Mapping[str, Any],
    source_zone: str = 'battlefield',
) -> FixedTapCostPlan:
    """Validate a complete fixed tap selection before authoritative mutation."""

    cost = choice.fixed_tap_cost()
    if cost is None:
        raise FixedTapActivationCostError(
            "Activation does not carry a fixed tap cost"
        )
    return _prepare_tap_selection(host, seat, source, cost, response, source_zone)


def _other_artifact_tap(count: int) -> FixedTapActivationCost:
    return FixedTapActivationCost(
        count, _tap_query(types_all=("artifact",), exclude_ref="$source"), another=True,
    )


def prepare_announced_artifact_tap(host, seat, source, response, value) -> FixedTapCostPlan | None:
    """Bind X distinct public objects. Zero leaves just the standard source symbol."""
    if type(value) is not int or value < 0:
        raise FixedTapActivationCostError("Selected artifact count must be a nonnegative integer")
    if value == 0:
        _submitted_cost_refs(response, count=0)
        return None
    return _prepare_tap_selection(host, seat, source, _other_artifact_tap(value), response, "battlefield")


def _prepare_tap_selection(host, seat, source, cost, response, source_zone) -> FixedTapCostPlan:
    if (
        source_zone not in {'battlefield','hand','graveyard'} or source.zone != source_zone
        or (source.controller if source_zone == 'battlefield' else source.owner) != seat
        or source.phased_out
    ):
        raise FixedTapActivationCostError(
            "Activation source is no longer available for its tap cost"
        )
    submitted = _submitted_cost_refs(response, count=cost.count)
    available = {
        candidate.object_ref: candidate
        for candidate in _fixed_tap_candidates(
            host, actor=seat, source=source, cost=cost
        )
    }
    selected = tuple(available.get(ref) for ref in submitted)
    if any(candidate is None for candidate in selected):
        raise FixedTapActivationCostError(
            "Tap-cost objects must be untapped matching permanents you control"
        )
    return FixedTapCostPlan(
        seat=seat,
        source_object_id=source.object_id,
        source_logical_object_id=source.logical_object_id,
        cost=cost,
        selected=tuple(candidate for candidate in selected if candidate is not None),
        source_zone=source_zone,
    )


def commit_fixed_tap_cost(
    host: ActivationCostHost, plan: FixedTapCostPlan, *, tap_source: bool = False
) -> list[str]:
    """Revalidate and atomically commit one prepared fixed tap selection."""

    if type(tap_source) is not bool:
        raise FixedTapActivationCostError("Source tap flag must be boolean")
    source = host.state.cards.get(plan.source_object_id)
    if (
        source is None
        or source.zone != plan.source_zone
        or (source.controller if plan.source_zone == 'battlefield' else source.owner) != plan.seat
        or source.phased_out
        or source.logical_object_id != plan.source_logical_object_id
    ):
        raise FixedTapActivationCostError(
            "Activation source changed before tap-cost commitment"
        )
    current = {
        candidate.object_id: candidate
        for candidate in _fixed_tap_candidates(
            host, actor=plan.seat, source=source, cost=plan.cost
        )
    }
    if any(current.get(candidate.object_id) != candidate for candidate in plan.selected):
        raise FixedTapActivationCostError(
            "A selected tap-cost object changed before commitment"
        )
    if tap_source and (plan.source_zone != 'battlefield' or source.tapped or any(candidate.object_id==source.object_id for candidate in plan.selected)):
        raise FixedTapActivationCostError("Source tap and selected tap costs require distinct untapped objects")
    if tap_source:
        set_permanent_tapped(host,source.ref,actor=plan.seat,tapped=True,reason="activated ability cost",log=False,semantic_events=False)
    for candidate in plan.selected:
        set_permanent_tapped(
            host,
            candidate.object_ref,
            actor=plan.seat,
            tapped=True,
            reason="activated ability cost",
            logical_object_id=candidate.logical_object_id,
            log=False,
            semantic_events=False,
        )
    dispatch_tapped_cost_group(
        host, (*((source,) if tap_source else ()), *(host.state.cards[candidate.object_id] for candidate in plan.selected)),
        reason="activated ability cost",
    )
    host._log(
        plan.seat,
        "cost.tap_selected",
        f"{plan.seat} tapped {len(plan.selected)+int(tap_source)} object(s) to activate {source.ref}.",
        {
            "source": source.ref,
            "objects": [*((source.ref,) if tap_source else ()), *(candidate.object_ref for candidate in plan.selected)],
        },
        importance=1,
        changed_objects=[*((source.object_id,) if tap_source else ()), *(candidate.object_id for candidate in plan.selected)],
        changed_players=[plan.seat],
    )
    return [candidate.object_id for candidate in plan.selected]


def pay_fixed_tap_cost(
    host: ActivationCostHost,
    *,
    seat: str,
    source: Any,
    choice: Any,
    response: Mapping[str, Any],
    tap_source: bool = False,
    source_zone: str = 'battlefield',
) -> list[str]:
    return commit_fixed_tap_cost(
        host,
        prepare_fixed_tap_cost(
            host,
            seat=seat,
            source=source,
            choice=choice,
            response=response,
            source_zone=source_zone,
        ),
        tap_source=tap_source,
    )


def valid_craft_route(ability, source=None):
    """Bind ordered slots and their source exclusions to the printed craft route."""
    if not ability.ability_id.startswith("craft_"):
        return True
    from ..abilities import _craft_keyword_abilities

    # A registered program binds the compiled route to its physical source.
    # Parsing the printed line alone cannot supply this registration key.
    if ability.builtin_semantic_key is not None:
        if (source is None or type(source.oracle_id) is not str or not source.oracle_id
                or ability.builtin_semantic_key != f"{source.oracle_id}:ability:{ability.ability_id}"):
            return False
        ability = replace(ability, builtin_semantic_key=None)

    if (ability.exile_source is not True or ability.sorcery_speed is not True
            or ability.mana_ability or ability.zones != ("battlefield",)
            or not ability.choices or type(ability.oracle_line) is not str
            or any(type(choice.count) is not int or type(choice.another) is not bool
                   for choice in ability.choices)):
        return False
    return any(
        # Only source line numbering changes when compiling a line in isolation.
        # Compare the original declaration before ordinary payment modifiers.
        replace(route, line_index=ability.line_index) == ability
        and all(type(amount) is int for amount in ability.mana.values())
        for route in _craft_keyword_abilities(ability.oracle_line, 0)
    )


def craft_materials(host, actor, source, ability, response):
    """Pin ordered materials before any payment using the ordinary cost query."""
    if not ability.ability_id.startswith("craft_"):
        return ()
    from .activation.model import ActivationProposalError

    if not valid_craft_route(ability, source) or "exile_cards" in response:
        raise ActivationProposalError("Invalid craft payment route", reason="invalid_craft_materials")
    try:
        refs = _submitted_cost_refs(response, count=len(ability.choices))
    except FixedTapActivationCostError as exc:
        raise ActivationProposalError("Choose distinct craft materials", reason="invalid_craft_materials") from exc
    if not refs:
        raise ActivationProposalError("Missing craft materials", reason="invalid_craft_materials")
    materials = []
    used = {source.object_id}
    for choice, ref in zip(ability.choices, refs):
        if ref not in activation_choice_candidates(host, actor, source, choice):
            raise ActivationProposalError("Ineligible craft material", reason="invalid_craft_materials")
        card = host._resolve_object(actor, ref, zones={choice.zone},
                                    controlled_only=choice.zone == "battlefield", owned_only=choice.zone == "graveyard")
        if card.object_id in used or type(card.logical_object_id) is not str or not card.logical_object_id:
            raise ActivationProposalError("Invalid craft identity", reason="invalid_craft_materials")
        used.add(card.object_id)
        materials.append((card.object_id, card.logical_object_id))
    return tuple(materials)


def activation_choice_candidates(
    host: ActivationCostHost,
    actor: str,
    source: Any,
    choice: Any,
    *,
    ability: Any = None,
) -> tuple[str, ...]:
    """Return the canonical legal objects for one activation cost choice."""
    from ..activation_cost_choice import ANNOUNCED_ARTIFACT_TAP_KIND
    from .linked_vehicle_token import COST_KIND as VEHICLE_COMPONENT_COST, component_candidates

    if choice.kind == ANNOUNCED_ARTIFACT_TAP_KIND:
        return fixed_tap_cost_candidates(host, actor=actor, source=source, cost=_other_artifact_tap(1))
    if choice.kind == VEHICLE_COMPONENT_COST:
        return component_candidates(host, actor, source)
    from .selected_untap_price import COST_KIND
    if choice.kind == COST_KIND:
        from .activation.selected_untap_payment import selected_untap_candidates
        return selected_untap_candidates(host, actor, source)
    from .selected_counter_costs import (
        BLIGHT_ACTIVATION_COST_KIND, SELECTED_COUNTER_COST_CAPABILITIES, SELECTED_MINUS_COUNTER_COST_KIND,
        blight_activation_cost_candidates, counter_cost_candidates_with_mana, selected_counter_cost_candidates,
    )
    if choice.kind == BLIGHT_ACTIVATION_COST_KIND and ability is not None:
        return blight_activation_cost_candidates(host, actor, source, ability, choice)
    if choice.kind == SELECTED_MINUS_COUNTER_COST_KIND and ability is not None:
        return counter_cost_candidates_with_mana(host, actor, source, ability, choice)
    if choice.kind in SELECTED_COUNTER_COST_CAPABILITIES:
        return selected_counter_cost_candidates(host, actor, choice, exclude_object_id=(source.object_id if source is not None else None))
    from .forage import FORAGE_COST_KIND, forage_candidates

    if choice.kind == FORAGE_COST_KIND:
        return forage_candidates(host, actor)
    typed_cost = choice.fixed_zone_change_cost()
    if typed_cost is not None:
        if choice.sacrifice_schema_version == LAND_SUBTYPE_PAIR_VERSION:
            return tuple(dict.fromkeys(ref for group in land_subtype_pair_candidates(host, actor, typed_cost) for ref in group))
        candidates = fixed_zone_change_cost_candidates(
            host,
            actor=actor,
            cost=typed_cost,
            activation_source_ref=source.ref,
            exclude_object_id=(source.object_id if choice.another else None),
        )
        if choice.sacrifice_schema_version == CHOSEN_TYPE_PRICE:
            return chosen_candidates(host, actor, source, candidates)
        return candidates
    tap_cost = choice.fixed_tap_cost()
    if tap_cost is not None:
        return fixed_tap_cost_candidates(
            host,
            actor=actor,
            source=source,
            cost=tap_cost,
        )
    candidates: list[str] = []
    for object_id in host.state.players[actor].zones.get(choice.zone, []):
        card = host.state.cards[object_id]
        if choice.zone == "battlefield":
            if card.controller != actor or card.phased_out:
                continue
        elif card.owner != actor:
            continue
        if choice.another and card.object_id == source.object_id:
            continue
        if choice.card_type:
            types, subtypes, _ = host._type_parts(
                str(host._effective_card_data(card).get("type_line") or "")
            )
            required = choice.card_type.casefold()
            if required not in types and required not in subtypes:
                continue
        candidates.append(card.ref)
    return tuple(candidates)


def fixed_combat_return_cost_context(
    host: ActivationCostHost,
    *,
    actor: str,
    source: Any,
    ability: Any,
    response: Mapping[str, Any],
) -> FrozenMap | None:
    """Freeze the paid attack recipient before the attacker changes zones."""

    choices = tuple(
        choice
        for choice in ability.choices
        if choice.kind == FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND
    )
    if not choices:
        return None
    if len(choices) != 1 or len(ability.choices) != 1:
        raise FixedTapActivationCostError(
            "A combat-return activation requires one isolated object cost"
        )
    raw = response.get("cost_cards") or response.get("cost_objects") or ()
    if not isinstance(raw, (list, tuple)) or len(raw) != 1:
        raise FixedTapActivationCostError(
            "A combat-return activation requires one selected attacker"
        )
    ref = raw[0]
    candidates = activation_choice_candidates(
        host, actor, source, choices[0]
    )
    if type(ref) is not str or ref not in candidates:
        raise FixedTapActivationCostError(
            "The selected unblocked attacker is no longer legal"
        )
    card = next(
        (
            host.state.cards[object_id]
            for object_id in host.state.players[actor].zones["battlefield"]
            if host.state.cards[object_id].ref == ref
        ),
        None,
    )
    target = (
        host.state.combat.attack_target_context.get(card.object_id)
        if card is not None and host.state.combat is not None
        else None
    )
    if not isinstance(target, Mapping):
        raise FixedTapActivationCostError(
            "The selected attacker has no current attack recipient"
        )
    # The combat ledger also tracks a Battle's controller for influence.
    # Only its protector and incarnation belong to the paid attack target.
    target = dict(target)
    if target.get("kind") == "battle" and "battle_controller" in target:
        if target["battle_controller"] not in host.state.players:
            raise FixedTapActivationCostError("Invalid Battle controller")
        target.pop("battle_controller")
    return FrozenMap(target)


__all__ = [
    "FIXED_TAP_ACTIVATION_COST_KIND",
    "FixedTapActivationCost",
    "FixedTapActivationCostError",
    "FixedTapCostCandidate",
    "FixedTapCostPlan",
    "activation_choice_candidates",
    "commit_fixed_tap_cost",
    "fixed_tap_cost_candidates",
    "fixed_combat_return_cost_context",
    "pay_fixed_tap_cost",
    "prepare_fixed_tap_cost",
]
