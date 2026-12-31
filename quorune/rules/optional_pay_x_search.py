"""Neutral runtime and capability owner for self-entry optional pay-{X} subtype library search.

CR 107.3, 118.5, 603.2, 608.2c, 608.2d, 701.23a, 701.23b, 701.24:
"When this creature enters, you may pay {X}. If you do, search your library for
an Equipment card with mana value X or less, put that card onto the battlefield,
then shuffle."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..card_program_faces import prospective_face_view
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key
from .library_search_rules import library_search_constraint, library_search_object_ids


FIELD = "optional_pay_x_search_version"
VERSION = 1
SPEC_FIELD = "optional_pay_x_search"
OPERATION = "optional_pay_x_search"
CAPABILITY = "trigger.etb.optional_pay_x_subtype_search"
MECHANIC = "optional-pay-x-subtype-library-search"
TEMPLATE = "self-entry-optional-pay-x-subtype-search-v1"

DEPENDENCIES = (
    CAPABILITY,
    "effect.choice.optional_fixed_mana_payment",
    "library.search.fixed_counted",
    "library.order.fixed_controller",
    "zone.change.destination_replacement",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

SUPPORTED_DESTINATIONS: frozenset[str] = frozenset({"battlefield"})

_RESERVED_SUBTYPE_WORDS = frozenset({
    "a",
    "an",
    "and",
    "artifact",
    "basic",
    "battle",
    "card",
    "creature",
    "enchantment",
    "instant",
    "kindred",
    "land",
    "legendary",
    "nonland",
    "or",
    "permanent",
    "planeswalker",
    "snow",
    "sorcery",
    "tapped",
    "the",
    "token",
    "tribal",
    "with",
})

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "subtype", "destination"})
_MAX_X_SEARCH_UPPER = 0x7FFFFFFF


def _normalize_subtype(raw_subtype: Any) -> str:
    if type(raw_subtype) is not str:
        raise ValueError("Search subtype must be a string")
    words = raw_subtype.split()
    if not words or raw_subtype != " ".join(words):
        raise ValueError("Search subtype must be normalized capitalized words")
    for word in words:
        if not word.isalpha() or not word[0].isupper() or not word[1:].islower():
            raise ValueError(f"Invalid card subtype for search specification: {raw_subtype!r}")
        if word.casefold() in _RESERVED_SUBTYPE_WORDS:
            raise ValueError(f"Reserved word is not a valid search subtype: {word!r}")
    return " ".join(words)


@dataclass(frozen=True, slots=True)
class OptionalPayXSearchSpec:
    """Closed specification for an optional pay-{X} subtype library search."""

    controller: str = "$controller"
    subtype: str = "Equipment"
    destination: str = "battlefield"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Optional pay-X search controller must be a nonempty string")
        object.__setattr__(self, "subtype", _normalize_subtype(self.subtype))
        if type(self.destination) is not str or self.destination not in SUPPORTED_DESTINATIONS:
            raise ValueError(f"Unsupported optional pay-X search destination: {self.destination!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "subtype": self.subtype,
            "destination": self.destination,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> OptionalPayXSearchSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Optional pay-X search spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Optional pay-X search spec has invalid keys")
        return cls(
            controller=data["controller"],
            subtype=data["subtype"],
            destination=data["destination"],
        )


@dataclass(frozen=True, slots=True)
class OptionalPayXSearchResult:
    """Committed outcome of resolving one optional pay-{X} subtype library search."""

    paid: bool
    declined: bool
    amount_paid: int
    searched: bool
    shuffled: bool
    found_ref: str | None
    found_object_id: str | None
    fail_to_find: bool
    search_prohibited: bool


def optional_pay_x_search_effect(
    *,
    controller: str = "$controller",
    subtype: str = "Equipment",
    destination: str = "battlefield",
) -> dict[str, Any]:
    """Build the closed effect dict for a self-entry optional pay-{X} subtype search."""
    spec = OptionalPayXSearchSpec(
        controller=controller,
        subtype=subtype,
        destination=destination,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_optional_pay_x_search_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> OptionalPayXSearchSpec:
    """Validate and decode one closed optional pay-{X} subtype search effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Optional pay-X search effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Optional pay-X search effect has an invalid shape or version")
    spec = OptionalPayXSearchSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Optional pay-X search effect controller does not match expected controller")
    return spec


def optional_pay_x_search_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects and target schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_optional_pay_x_search_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "event_condition", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    return (
        getattr(program, "event", None) == "permanent.enter.self"
        and getattr(program, "active_zone", None) == "battlefield"
    )


def optional_pay_x_search_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching trigger program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = optional_pay_x_search_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Optional pay-X subtype search requires its exact untargeted battlefield self-entry trigger program"
        )
    return required


def max_affordable_generic_x(host: Any, player: str) -> int:
    """Return the maximum nonnegative generic mana {X} ``player`` can currently pay."""
    if type(player) is not str or player not in host.active_seats:
        return 0
    if not host._cost_is_affordable(player, host._mana_vector({"GENERIC": 1})):
        return 0
    low, high = 1, 2
    while high <= _MAX_X_SEARCH_UPPER and host._cost_is_affordable(player, host._mana_vector({"GENERIC": high})):
        low = high
        high *= 2
    high = min(high, _MAX_X_SEARCH_UPPER + 1)
    while low + 1 < high:
        mid = (low + high) // 2
        if host._cost_is_affordable(player, host._mana_vector({"GENERIC": mid})):
            low = mid
        else:
            high = mid
    return low


def _card_matches_subtype_and_mv(
    host: Any,
    card: Any,
    *,
    subtype_cf: str,
    max_mana_value: int,
) -> bool:
    if not getattr(card, "is_card_object", False):
        return False
    record = host.card_record(card)
    face = record.faces[0].get("name") if record is not None and getattr(record, "faces", ()) else None
    visible = host._effective_card_data(prospective_face_view(record, card, face))
    _types, subtypes, _supertypes = host._type_parts(str(visible.get("type_line") or ""))
    if subtype_cf not in {str(s).casefold() for s in subtypes}:
        return False
    try:
        mv = public_mana_value(visible)
    except ValueError:
        return False
    return mv <= max_mana_value


def qualifying_library_refs(
    host: Any,
    actor: str,
    subtype: str,
    max_mana_value: int,
) -> tuple[str, ...]:
    """Return sorted refs of library cards matching ``subtype`` with mana value <= ``max_mana_value``.

    Respects active library-search prohibitions and top-N search limits via
    ``library_search_object_ids``. Never reveals non-matching cards.
    """
    if type(max_mana_value) is not int or max_mana_value < 0:
        raise ValueError("Search mana value bound must be a nonnegative integer")
    subtype_cf = _normalize_subtype(subtype).casefold()
    scoped_ids = library_search_object_ids(host, actor, "library", searching_player=actor)
    refs: list[str] = []
    for object_id in scoped_ids:
        card = host.state.cards.get(object_id)
        if card is None or card.zone != "library" or card.owner != actor:
            continue
        if _card_matches_subtype_and_mv(
            host,
            card,
            subtype_cf=subtype_cf,
            max_mana_value=max_mana_value,
        ):
            refs.append(card.ref)
    return tuple(sorted(refs))


def _resolve_library_card_by_ref(host: Any, actor: str, ref: str) -> Any | None:
    scoped_ids = set(library_search_object_ids(host, actor, "library", searching_player=actor))
    for object_id in host.state.players[actor].zones["library"]:
        if object_id not in scoped_ids:
            continue
        card = host.state.cards.get(object_id)
        if card is not None and card.zone == "library" and card.owner == actor and card.ref == ref:
            return card
    return None


def resolve_optional_pay_x_search(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    pay: bool,
    x_value: int | None = None,
    selected_ref: str | None = None,
    source_card: Any | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    stack_item: Any | None = None,
    payment_response: Mapping[str, Any] | None = None,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> OptionalPayXSearchResult:
    """Resolve one optional pay-{X} subtype library search instruction.

    Guarantees:
    - Wrong actor, malformed effect, non-bool ``pay``, invalid ``x_value``, unaffordable
      mana cost, or ineligible ``selected_ref`` fail closed with ``GameRuleError`` BEFORE
      any state mutation (leaving ``authoritative_state_hash`` unchanged).
    - Decline (``pay=False``) spends no mana and leaves the library unsearched and unshuffled.
    - Accepting with ``x_value=0`` is legal (CR 107.3 / 118.5): spends no mana, searches
      for matching cards with mana value 0 or less, and shuffles.
    - Fail-to-find (``selected_ref=None``) is always legal for hidden library searches
      (CR 701.23b), even when qualifying cards exist, and still shuffles after searching.
    - If library searching is prohibited (CR 101.2 / 701.23a), the optional mana cost may
      still be paid, but the library is neither searched nor shuffled.
    - Error messages never disclose non-matching or hidden library contents.
    """
    from ..errors import GameRuleError

    del source_card, source_ref
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Optional pay-X search requires an active acting player")
    if type(pay) is not bool:
        raise GameRuleError("Optional pay-X search decision must be a boolean")

    try:
        spec = parse_optional_pay_x_search_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve optional pay-X search")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    if not pay:
        if x_value is not None or selected_ref is not None:
            raise GameRuleError("Declined optional pay-X search cannot include a payment or selection")
        return OptionalPayXSearchResult(
            paid=False,
            declined=True,
            amount_paid=0,
            searched=False,
            shuffled=False,
            found_ref=None,
            found_object_id=None,
            fail_to_find=False,
            search_prohibited=False,
        )

    if type(x_value) is not int or x_value < 0:
        raise GameRuleError("Optional pay-X search requires a nonnegative integer X value")
    if selected_ref is not None and (type(selected_ref) is not str or not selected_ref):
        raise GameRuleError("Selected library reference must be a nonempty string or None")

    # Pre-validate affordability and search selection before ANY mutation.
    requirements = host._mana_vector({"GENERIC": x_value})
    if x_value > 0 and not host._cost_is_affordable(actor, requirements):
        raise GameRuleError("Cannot pay the announced mana amount")

    search_prohibited = library_search_constraint(host, actor, library_owner=actor).prohibited
    eligible_refs = () if search_prohibited else qualifying_library_refs(host, actor, spec.subtype, x_value)
    target_card = None
    if selected_ref is not None:
        if search_prohibited or selected_ref not in eligible_refs:
            raise GameRuleError("Selected card is not an eligible library match")
        target_card = _resolve_library_card_by_ref(host, actor, selected_ref)
        if target_card is None:
            raise GameRuleError("Selected card is not an eligible library match")

    # Commit mana payment only after all validation succeeds.
    if x_value > 0:
        response = dict(payment_response) if payment_response is not None else {"pay": "auto"}
        host._pay_for_cost(actor, requirements, response)

    if search_prohibited:
        return OptionalPayXSearchResult(
            paid=True,
            declined=False,
            amount_paid=x_value,
            searched=False,
            shuffled=False,
            found_ref=None,
            found_object_id=None,
            fail_to_find=False,
            search_prohibited=True,
        )

    found_ref: str | None = None
    found_object_id: str | None = None
    if target_card is not None:
        moved = host.move_card(
            target_card.object_id,
            spec.destination,
            controller=actor,
            reason=reason,
            reveal_to=host.active_seats,
            replacement_selections=replacement_selections,
        )
        found_ref = getattr(moved, "ref", target_card.ref)
        found_object_id = getattr(moved, "object_id", target_card.object_id)

    host.shuffle_library(actor, reason=reason, actor=actor)
    return OptionalPayXSearchResult(
        paid=True,
        declined=False,
        amount_paid=x_value,
        searched=True,
        shuffled=True,
        found_ref=found_ref,
        found_object_id=found_object_id,
        fail_to_find=found_ref is None,
        search_prohibited=False,
    )


def _query_host(query: Any) -> Any | None:
    host = getattr(query, "host", None)
    if host is not None and hasattr(host, "state"):
        return host
    if hasattr(query, "state") and hasattr(query.state, "players"):
        return query
    return None


def prepare_optional_pay_x_search(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the staged optional pay-{X} search decision without leaking library contents.

    Stages:
    - ``decide``: public boolean choice to pay {X} or decline.
    - ``amount``: public nonnegative integer choice for X bounded by current affordable mana.
    - ``search``: ``actor_private`` ObjectChoice (minimum=0, maximum<=1) over matching refs only.
    """
    from ..semantic_choices.model import ObjectChoice, ScalarChoice, SemanticChoiceError, requested_preparation

    stage = effect.get("_stage", "decide")
    try:
        base_effect = {
            "op": effect["op"],
            FIELD: effect[FIELD],
            SPEC_FIELD: effect[SPEC_FIELD],
        }
        spec = parse_optional_pay_x_search_effect(base_effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    source_ref = (
        effect.get("_source_ref")
        if "_source_ref" in effect
        else (getattr(context.source, "zone_object_ref", None) if context.source is not None else None)
    )
    host = _query_host(context.query)
    if stage == "decide":
        return requested_preparation(
            prompt=f"Pay {{X}} to search your library for a {spec.subtype} card with mana value X or less?",
            choice=ScalarChoice(
                field_name="accept",
                legal_values=(False, True),
                value_type="boolean",
            ),
            public_context=FrozenMap({
                "stack": context.stack_ref,
                "operation": OPERATION,
                "stage": "decide",
                "subtype": spec.subtype,
                "destination": spec.destination,
            }),
            continuation_effect=FrozenMap({
                **base_effect,
                "_choice_actor": context.actor,
                "_stack_label": context.stack_label,
                "_source_ref": source_ref,
                "_stage": "decide",
            }),
        )

    if stage == "amount":
        maximum = max_affordable_generic_x(host, context.actor) if host is not None else 0
        return requested_preparation(
            prompt=f"Choose X (0 to {maximum}) to pay for {spec.subtype} search.",
            choice=ScalarChoice(
                field_name="x",
                value_type="integer",
                minimum=0,
                maximum=maximum,
            ),
            public_context=FrozenMap({
                "stack": context.stack_ref,
                "operation": OPERATION,
                "stage": "amount",
                "subtype": spec.subtype,
                "destination": spec.destination,
                "maximum": maximum,
            }),
            continuation_effect=FrozenMap({
                **base_effect,
                "_choice_actor": context.actor,
                "_stack_label": context.stack_label,
                "_source_ref": source_ref,
                "_stage": "amount",
                "_maximum": maximum,
            }),
        )

    if stage == "search":
        x_value = effect.get("_x_value")
        if type(x_value) is not int or x_value < 0 or host is None:
            raise SemanticChoiceError("Optional pay-X search stage requires a validated nonnegative X value")
        eligible = qualifying_library_refs(host, context.actor, spec.subtype, x_value)
        return requested_preparation(
            prompt=f"Choose up to one {spec.subtype} card with mana value {x_value} or less from your library.",
            choice=ObjectChoice(
                field_name="selected_ref",
                legal_refs=eligible,
                zones=("library",),
                minimum=0,
                maximum=1 if eligible else 0,
                optional=True,
                visibility="actor_private",
                owner_relation="self",
            ),
            public_context=FrozenMap({
                "stack": context.stack_ref,
                "operation": OPERATION,
                "stage": "search",
                "subtype": spec.subtype,
                "destination": spec.destination,
                "x_value": x_value,
            }),
            continuation_effect=FrozenMap({
                **base_effect,
                "_choice_actor": context.actor,
                "_stack_label": context.stack_label,
                "_source_ref": source_ref,
                "_stage": "search",
                "_x_value": x_value,
            }),
        )

    raise SemanticChoiceError(f"Unknown optional pay-X search stage: {stage!r}")


def complete_optional_pay_x_search(continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
    """Validate one sealed response for the current optional pay-{X} search stage."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    actor = effect.get("_choice_actor")
    if type(actor) is not str or actor not in query.active_seats:
        raise SemanticChoiceError("Optional pay-X search actor is no longer active")
    base_effect = {
        "op": effect.get("op"),
        FIELD: effect.get(FIELD),
        SPEC_FIELD: effect.get(SPEC_FIELD),
    }
    try:
        spec = parse_optional_pay_x_search_effect(base_effect, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    stage = effect.get("_stage")
    if stage == "decide":
        accept = response.get("accept")
        if type(accept) is not bool:
            raise SemanticChoiceError("Optional pay-X search decision must be a boolean")
        if not accept:
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    **base_effect,
                    "_source_ref": effect.get("_source_ref"),
                    "_stage": "amount",
                }),
            ),
        )

    if stage == "amount":
        x_value = response.get("x")
        maximum = effect.get("_maximum")
        if type(maximum) is not int or type(x_value) is not int or not 0 <= x_value <= maximum:
            raise SemanticChoiceError("Chosen X value is outside the affordable range")
        host = _query_host(query)
        if x_value > 0 and host is not None and not host._cost_is_affordable(actor, host._mana_vector({"GENERIC": x_value})):
            raise SemanticChoiceError("Cannot pay the chosen mana amount")
        return SemanticChoiceCompletion(
            prepend_effects=(
                FrozenMap({
                    **base_effect,
                    "_source_ref": effect.get("_source_ref"),
                    "_stage": "search",
                    "_x_value": x_value,
                }),
            ),
        )

    if stage == "search":
        x_value = effect.get("_x_value")
        if type(x_value) is not int or x_value < 0:
            raise SemanticChoiceError("Optional pay-X search lost its validated X value")
        selected = response.get("selected_ref")
        selected_ref: str | None
        if selected is None or selected == () or selected == []:
            selected_ref = None
        elif type(selected) is str and selected:
            selected_ref = selected
        elif isinstance(selected, (list, tuple)) and len(selected) == 1 and type(selected[0]) is str and selected[0]:
            selected_ref = selected[0]
        else:
            raise SemanticChoiceError("Library search selection must be at most one card reference")
        host = _query_host(query)
        if selected_ref is not None and host is not None:
            eligible = qualifying_library_refs(host, actor, spec.subtype, x_value)
            if selected_ref not in eligible:
                raise SemanticChoiceError("Selected card is not an eligible library match")
        domain_effect = {
            **base_effect,
            SPEC_FIELD: thaw_value(base_effect[SPEC_FIELD]),
            "pay": True,
            "x_value": x_value,
            "selected_ref": selected_ref,
            "source_ref": effect.get("_source_ref"),
        }
        return intent_completion(
            intent=DomainEffectIntent(
                actor=actor,
                operation=OPERATION,
                effect=domain_effect,
                reason=effect.get("_stack_label", OPERATION),
            ),
        )

    raise SemanticChoiceError(f"Unknown optional pay-X search stage: {stage!r}")


__all__ = [
    "CAPABILITY",
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "OptionalPayXSearchResult",
    "OptionalPayXSearchSpec",
    "SPEC_FIELD",
    "SUPPORTED_DESTINATIONS",
    "TEMPLATE",
    "VERSION",
    "complete_optional_pay_x_search",
    "max_affordable_generic_x",
    "optional_pay_x_search_effect",
    "optional_pay_x_search_node_capabilities",
    "optional_pay_x_search_runtime_dependencies",
    "parse_optional_pay_x_search_effect",
    "prepare_optional_pay_x_search",
    "qualifying_library_refs",
    "resolve_optional_pay_x_search",
]
