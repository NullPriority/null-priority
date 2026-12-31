"""Neutral runtime and capability helper for ETB opponent sacrifice-unless-pay triggers.

CR 101.4, 118.12, 603.2, 608.2c, 614.6, 701.17a:
"When this creature enters, each opponent sacrifices a permanent unless they pay {N}."

Reuses existing mana-payment and affected-player sacrifice owners with zero new
capabilities.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "etb_opponent_sacrifice_unless_pay_version"
VERSION = 1
SPEC_FIELD = "etb_opponent_sacrifice_unless_pay"
OPERATION = "etb_opponent_sacrifice_unless_pay"
EVENT = "permanent.enter.self"
ACTIVE_ZONE = "battlefield"
VARIANT = "source_enters_battlefield"
MECHANIC = "etb-opponent-sacrifice-unless-pay"
TEMPLATE = "etb-opponent-sacrifice-unless-pay-v1"

DEPENDENCIES: tuple[str, ...] = (
    "choice.affected_player.fixed_sacrifice",
    "effect.choice.optional_fixed_mana_payment",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

SUPPORTED_PERMANENT_TYPES: tuple[str, ...] = (
    "permanent",
    "creature",
    "artifact",
    "enchantment",
    "land",
    "planeswalker",
)
_SUPPORTED_PERMANENT_TYPE_SET = frozenset(SUPPORTED_PERMANENT_TYPES)
_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "generic_mana_cost", "permanent_type"})
_ALLOWED_DECISION_KEYS = frozenset({"pay", "payment_response", "selected_ref", "replacement_selections"})


@dataclass(frozen=True, slots=True)
class EtbOpponentSacrificeUnlessPaySpec:
    """Closed specification for an ETB each-opponent sacrifice-unless-pay-{N} trigger."""

    controller: str = "$controller"
    generic_mana_cost: int = 1
    permanent_type: str = "permanent"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("ETB sacrifice-unless-pay controller must be a nonempty string")
        if type(self.generic_mana_cost) is not int or self.generic_mana_cost < 1:
            raise ValueError("ETB sacrifice-unless-pay generic_mana_cost must be a positive integer")
        if type(self.permanent_type) is not str or self.permanent_type not in _SUPPORTED_PERMANENT_TYPE_SET:
            raise ValueError(
                f"Unsupported permanent type for ETB sacrifice-unless-pay: {self.permanent_type!r}"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "generic_mana_cost": self.generic_mana_cost,
            "permanent_type": self.permanent_type,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> EtbOpponentSacrificeUnlessPaySpec:
        if not isinstance(raw, Mapping):
            raise ValueError("ETB sacrifice-unless-pay spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("ETB sacrifice-unless-pay spec has invalid keys")
        return cls(
            controller=data["controller"],
            generic_mana_cost=data["generic_mana_cost"],
            permanent_type=data["permanent_type"],
        )


@dataclass(frozen=True, slots=True)
class OpponentSacrificeUnlessPayOutcome:
    """Committed outcome for one opponent in APNAP resolution order."""

    opponent: str
    paid: bool
    mana_paid: int
    sacrificed: bool
    sacrificed_ref: str | None
    sacrificed_object_id: str | None
    sacrificed_logical_object_id: str | None
    redirected_by_replacement: bool
    no_eligible_permanent: bool
    unpayable: bool


@dataclass(frozen=True, slots=True)
class EtbOpponentSacrificeUnlessPayResult:
    """Committed outcome of resolving one ETB sacrifice-unless-pay trigger."""

    controller: str
    generic_mana_cost: int
    apnap_order: tuple[str, ...]
    outcomes: tuple[OpponentSacrificeUnlessPayOutcome, ...]


def etb_opponent_sacrifice_unless_pay_effect(
    *,
    controller: str = "$controller",
    generic_mana_cost: int = 1,
    permanent_type: str = "permanent",
) -> dict[str, Any]:
    """Build the closed effect dict for an ETB opponent sacrifice-unless-pay-{N} trigger."""
    spec = EtbOpponentSacrificeUnlessPaySpec(
        controller=controller,
        generic_mana_cost=generic_mana_cost,
        permanent_type=permanent_type,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_etb_opponent_sacrifice_unless_pay_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> EtbOpponentSacrificeUnlessPaySpec:
    """Validate and decode one closed ETB opponent sacrifice-unless-pay effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("ETB sacrifice-unless-pay effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("ETB sacrifice-unless-pay effect has an invalid shape or version")
    spec = EtbOpponentSacrificeUnlessPaySpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("ETB sacrifice-unless-pay controller does not match expected controller")
    return spec


def etb_opponent_sacrifice_unless_pay_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return reused capability dependencies when effects/schema match this owner."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_etb_opponent_sacrifice_unless_pay_effect(
            effects[0],
            expected_controller="$controller",
        )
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
    return (
        getattr(program, "active_zone", None) == ACTIVE_ZONE
        and getattr(program, "event", None) in {EVENT, "permanent.enter"}
    )


def etb_opponent_sacrifice_unless_pay_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused runtime capabilities for a matching program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    coverage = getattr(program, "coverage", ()) or ()
    if MECHANIC not in coverage and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = etb_opponent_sacrifice_unless_pay_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "ETB sacrifice-unless-pay requires its exact untargeted battlefield ETB trigger program"
        )
    return required


def _seat_order(host: Any) -> tuple[str, ...]:
    raw_order = getattr(host.state, "seat_order", None)
    active = tuple(host.active_seats)
    if raw_order:
        ordered = tuple(seat for seat in raw_order if seat in active)
        if len(ordered) == len(active):
            return ordered
    return active


def _are_opponents(host: Any, controller: str, seat: str) -> bool:
    if seat == controller:
        return False
    teams = getattr(host.state, "teams", None)
    if teams is not None and hasattr(teams, "are_opponents"):
        return bool(teams.are_opponents(controller, seat))
    return True


def apnap_opponents(host: Any, controller: str) -> tuple[str, ...]:
    """Return active opponents of ``controller`` ordered in APNAP turn order (CR 101.4)."""
    seats = _seat_order(host)
    if not seats:
        return ()
    active_player = getattr(host.state, "active_player", None)
    if active_player in seats:
        start = seats.index(active_player)
        rotated = seats[start:] + seats[:start]
    else:
        rotated = seats
    return tuple(seat for seat in rotated if _are_opponents(host, controller, seat))


def _card_effective_types(host: Any, card: Any) -> set[str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    return {str(t).casefold() for t in card_types}


def _matches_permanent_type(types: set[str], permanent_type: str) -> bool:
    if permanent_type == "permanent":
        return True
    return permanent_type in types


def controlled_matching_permanents(
    host: Any,
    *,
    player: str,
    permanent_type: str = "permanent",
) -> tuple[Any, ...]:
    """Return all live battlefield non-phased-out permanents controlled by ``player``."""
    if permanent_type not in _SUPPORTED_PERMANENT_TYPE_SET:
        raise ValueError(f"Unsupported permanent type: {permanent_type!r}")
    matched: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != player:
            continue
        if not _matches_permanent_type(_card_effective_types(host, card), permanent_type):
            continue
        matched.append(card)
    matched.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(matched)


def eligible_sacrifice_candidates(
    host: Any,
    *,
    player: str,
    permanent_type: str = "permanent",
) -> tuple[Any, ...]:
    """Return battlefield permanents ``player`` controls that may legally be sacrificed."""
    from ..sacrifice_prohibition_model import sacrifice_is_prohibited

    return tuple(
        card
        for card in controlled_matching_permanents(
            host,
            player=player,
            permanent_type=permanent_type,
        )
        if not sacrifice_is_prohibited(host.state, card)
    )


def _validate_decision_entry(opponent: str, raw: Any) -> dict[str, Any]:
    from ..errors import GameRuleError

    if not isinstance(raw, Mapping):
        raise GameRuleError(f"Decision for opponent {opponent} must be a mapping")
    extra = set(raw) - _ALLOWED_DECISION_KEYS
    if extra:
        raise GameRuleError(f"Unexpected decision keys for opponent {opponent}: {sorted(extra)}")
    pay = raw.get("pay", False)
    if type(pay) is not bool:
        raise GameRuleError(f"Payment decision for opponent {opponent} must be a boolean")
    payment_response = raw.get("payment_response")
    if payment_response is not None and not isinstance(payment_response, Mapping):
        raise GameRuleError(f"Payment response for opponent {opponent} must be a mapping")
    selected_ref = raw.get("selected_ref")
    if selected_ref is not None and (type(selected_ref) is not str or not selected_ref):
        raise GameRuleError(f"Selected sacrifice reference for opponent {opponent} must be a nonempty string")
    replacements = raw.get("replacement_selections", ())
    if not isinstance(replacements, (list, tuple)):
        raise GameRuleError(f"Replacement selections for opponent {opponent} must be a sequence")
    return {
        "pay": pay,
        "payment_response": payment_response,
        "selected_ref": selected_ref,
        "replacement_selections": tuple(replacements),
    }


def resolve_etb_opponent_sacrifice_unless_pay(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    decisions: Mapping[str, Mapping[str, Any]] | None = None,
    affected_player: str | None = None,
    source_card: Any | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    stack_item: Any | None = None,
) -> EtbOpponentSacrificeUnlessPayResult:
    """Resolve one ETB each-opponent sacrifice-unless-pay-{N} instruction in APNAP order.

    Guarantees (CR 101.4, 118.12, 608.2c, 614.6, 701.17a):
    - Malformed effects, inactive/wrong actors, unknown opponent decision keys,
      unpayable payment attempts, or invalid/uncontrolled/prohibited sacrifice
      selections fail closed with ``GameRuleError`` BEFORE any state mutation.
    - Opponents are processed strictly in APNAP turn order starting from the active player.
    - Paying ``{N}`` deducts mana from that opponent's pool/sources and skips sacrifice.
    - Declining (or being unable to pay) forces that opponent to sacrifice one eligible
      matching permanent they control; if they control none, it is a clean no-op.
    - A destination replacement effect redirecting the sacrificed permanent still counts
      as a committed sacrifice.
    """
    from ..errors import GameRuleError
    from ..semantic_runtime.zone_move_intent import MoveObjectsSimultaneouslyIntent
    from ..zone_trigger_events import ZoneTransitionKind
    from .counted_sacrifice_tokens import committed_sacrifice_count

    del source_card, source_ref
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("ETB sacrifice-unless-pay requires an active controlling player")
    try:
        spec = parse_etb_opponent_sacrifice_unless_pay_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    if affected_player is not None:
        if (
            type(affected_player) is not str
            or not affected_player
            or affected_player not in host.active_seats
        ):
            raise GameRuleError("ETB sacrifice-unless-pay requires an active affected opponent")
        if actor != affected_player:
            raise GameRuleError("Only the affected opponent may resolve their sacrifice-unless-pay choice")
        opponents: tuple[str, ...] = (affected_player,)
    else:
        resolved_controller = actor if spec.controller == "$controller" else spec.controller
        if resolved_controller != actor:
            raise GameRuleError("Only the controlling player may resolve ETB sacrifice-unless-pay")
        if stack_item is not None and getattr(stack_item, "controller", None) != actor:
            raise GameRuleError("Acting player does not control the resolving ability")
        opponents = apnap_opponents(host, actor)
    opponent_set = set(opponents)
    raw_decisions = decisions if decisions is not None else {}
    if not isinstance(raw_decisions, Mapping):
        raise GameRuleError("ETB sacrifice-unless-pay decisions must be a mapping")
    unknown_seats = set(raw_decisions) - opponent_set
    if unknown_seats:
        raise GameRuleError(
            f"Decisions supplied for non-opponent or inactive seats: {sorted(unknown_seats)}"
        )

    requirements = host._mana_vector({"GENERIC": spec.generic_mana_cost})

    # Pre-validate every opponent decision before ANY state mutation.
    planned = _plan_opponent_payments(host, opponents, raw_decisions, requirements, spec)

    outcomes: list[OpponentSacrificeUnlessPayOutcome] = []
    for opponent, entry, payable, by_ref in planned:
        if entry["pay"]:
            response = (
                dict(entry["payment_response"])
                if entry["payment_response"] is not None
                else {"pay": "auto"}
            )
            host._pay_for_cost(opponent, requirements, response)
            outcomes.append(
                OpponentSacrificeUnlessPayOutcome(
                    opponent=opponent,
                    paid=True,
                    mana_paid=spec.generic_mana_cost,
                    sacrificed=False,
                    sacrificed_ref=None,
                    sacrificed_object_id=None,
                    sacrificed_logical_object_id=None,
                    redirected_by_replacement=False,
                    no_eligible_permanent=False,
                    unpayable=False,
                )
            )
            continue

        if not by_ref:
            outcomes.append(
                OpponentSacrificeUnlessPayOutcome(
                    opponent=opponent,
                    paid=False,
                    mana_paid=0,
                    sacrificed=False,
                    sacrificed_ref=None,
                    sacrificed_object_id=None,
                    sacrificed_logical_object_id=None,
                    redirected_by_replacement=False,
                    no_eligible_permanent=True,
                    unpayable=not payable,
                )
            )
            continue

        chosen = by_ref[entry["selected_ref"]]
        chosen_oid = chosen.object_id
        chosen_lid = chosen.logical_object_id
        chosen_ref = chosen.ref
        host.move_objects_simultaneously_intent(
            MoveObjectsSimultaneouslyIntent(
                actor=opponent,
                object_refs=(chosen_ref,),
                expected_zones=("battlefield",),
                destination="graveyard",
                reason=reason,
                transition_kind=ZoneTransitionKind.SACRIFICE,
                controlled_only=True,
                replacement_selections=entry["replacement_selections"],
            )
        )
        committed = committed_sacrifice_count(host, ((chosen_oid, chosen_lid),)) == 1
        after_card = host.state.cards.get(chosen_oid)
        redirected = committed and (after_card is None or after_card.zone != "graveyard")
        outcomes.append(
            OpponentSacrificeUnlessPayOutcome(
                opponent=opponent,
                paid=False,
                mana_paid=0,
                sacrificed=committed,
                sacrificed_ref=chosen_ref if committed else None,
                sacrificed_object_id=chosen_oid if committed else None,
                sacrificed_logical_object_id=chosen_lid if committed else None,
                redirected_by_replacement=redirected,
                no_eligible_permanent=False,
                unpayable=not payable,
            )
        )

    return EtbOpponentSacrificeUnlessPayResult(
        controller=actor,
        generic_mana_cost=spec.generic_mana_cost,
        apnap_order=opponents,
        outcomes=tuple(outcomes),
    )


def _query_eligible_sacrifice_refs(
    query: Any,
    *,
    player: str,
    permanent_type: str,
) -> tuple[tuple[str, str], ...]:
    rows = query.objects(zones=("battlefield",), controller=player)
    eligible: list[tuple[str, str]] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        row_types = {str(t).casefold() for t in row.types}
        if not _matches_permanent_type(row_types, permanent_type):
            continue
        if not getattr(row, "sacrifice_prohibited", False):
            eligible.append((row.ref, row.logical_object_id))
    return tuple(sorted(eligible))


_INTERNAL_PREPARE_KEYS = frozenset({
    "_affected_player",
    "_payable",
    "_opponent_queue",
    "_decisions_acc",
    "_controller",
    "player",
    "_choice_actor",
    "_stack_label",
    "_sacrifice_candidates",
})
_SINGLE_CONTINUATION_KEYS = frozenset({
    "op",
    FIELD,
    SPEC_FIELD,
    "_choice_actor",
    "_affected_player",
    "_stack_label",
    "_payable",
    "_sacrifice_candidates",
})
_APNAP_CONTINUATION_KEYS = _SINGLE_CONTINUATION_KEYS | frozenset({
    "_controller",
    "_opponent_queue",
    "_decisions_acc",
    "player",
})


def _query_apnap_opponents(query: Any, controller: str) -> tuple[str, ...]:
    active = tuple(getattr(query, "active_seats", ()) or ())
    if not active:
        return ()
    raw_order = getattr(query, "apnap_order", None)
    if raw_order:
        ordered = tuple(seat for seat in raw_order if seat in active)
        if len(ordered) != len(active):
            ordered = active
    else:
        ordered = active
    team_groups = getattr(query, "team_groups", None)
    same_team: set[str] = set()
    if team_groups:
        for group in team_groups:
            if controller in group:
                same_team.update(group)
    return tuple(seat for seat in ordered if seat != controller and seat not in same_team)


def _query_is_payable(
    effect: Mapping[str, Any],
    context: Any,
    player: str,
    generic_mana_cost: int,
) -> bool:
    if "_payable" in effect:
        return bool(effect["_payable"])
    from ..semantic_choices.context import shared_host_from_context_29cd3880

    host = shared_host_from_context_29cd3880(context)
    if host is not None:
        requirements = host._mana_vector({"GENERIC": generic_mana_cost})
        return bool(host._cost_is_affordable(player, requirements))
    cost_req = {"GENERIC": generic_mana_cost}
    cost_aff = getattr(context.query, "cost_is_affordable", None) or getattr(context.query, "cost_affordable", None)
    if callable(cost_aff) and cost_aff(player, cost_req):
        return True
    mana_pool_fn = getattr(context.query, "mana_pool", None)
    if callable(mana_pool_fn):
        pool = mana_pool_fn(player)
        if isinstance(pool, Mapping):
            total = sum(v for v in pool.values() if type(v) is int and v > 0)
            return total >= generic_mana_cost
    return False


def _prepare_single_opponent_choice(
    base_effect: Mapping[str, Any],
    raw_effect: Mapping[str, Any],
    context: Any,
    spec: EtbOpponentSacrificeUnlessPaySpec,
    affected_player: str,
    *,
    extra_continuation: Mapping[str, Any] | None = None,
) -> Any:
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    if affected_player not in context.query.active_seats:
        raise SemanticChoiceError("ETB sacrifice-unless-pay opponent is no longer active")

    payable = _query_is_payable(raw_effect, context, affected_player, spec.generic_mana_cost)
    eligible = _query_eligible_sacrifice_refs(
        context.query,
        player=affected_player,
        permanent_type=spec.permanent_type,
    )
    continuation_dict: dict[str, Any] = {
        **dict(base_effect),
        "_choice_actor": affected_player,
        "_affected_player": affected_player,
        "_stack_label": context.stack_label,
        "_payable": payable,
        "_sacrifice_candidates": eligible,
    }
    if extra_continuation:
        continuation_dict.update(extra_continuation)
    continuation_effect = FrozenMap(continuation_dict)
    if not eligible:
        return automatic_preparation(
            continuation_effect=continuation_effect,
            reason=f"no eligible {spec.permanent_type} to sacrifice",
        )
    return requested_preparation(
        prompt=(
            f"Pay {{{spec.generic_mana_cost}}} or sacrifice a {spec.permanent_type} you control."
        ),
        choice=ObjectChoice(
            field_name="objects",
            legal_refs=tuple(ref for ref, _ in eligible),
            zones=("battlefield",),
            minimum=0 if payable else 1,
            maximum=1,
            optional=payable,
            controller_relation="actor",
            owner_relation="any",
        ),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": base_effect["op"],
            "affected_player": affected_player,
            "generic_mana_cost": spec.generic_mana_cost,
            "permanent_type": spec.permanent_type,
            "payable": payable,
        }),
        continuation_effect=continuation_effect,
    )


def _commit_apnap_decisions_intent(
    *,
    base_effect: Mapping[str, Any],
    controller: str,
    decisions_acc: Mapping[str, Mapping[str, Any]],
    active_seats: Sequence[str] | frozenset[str] | set[str],
    reason: str,
) -> Any:
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    active_set = set(active_seats)
    final_decisions = {
        seat: dict(entry)
        for seat, entry in decisions_acc.items()
        if seat in active_set
    }
    return DomainEffectIntent(
        actor=controller,
        operation=OPERATION,
        effect={
            "op": OPERATION,
            FIELD: VERSION,
            SPEC_FIELD: thaw_value(base_effect[SPEC_FIELD]),
            "decisions": final_decisions,
        },
        reason=reason,
    )


def prepare_etb_opponent_sacrifice_unless_pay(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the pay-{N} or sacrifice choice to each opponent in APNAP order.

    Backward compatible when ``_affected_player`` (or ``context.affected_player``)
    is explicitly supplied without ``_opponent_queue``.
    """
    from ..semantic_choices.model import SemanticChoiceError, automatic_preparation

    base_effect = {
        key: value
        for key, value in effect.items()
        if key not in _INTERNAL_PREPARE_KEYS
    }
    try:
        spec = parse_etb_opponent_sacrifice_unless_pay_effect(
            base_effect,
            expected_controller=None,
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    expected_ctrl = getattr(context, "stack_controller", None) or getattr(context, "actor", None)
    if spec.controller != "$controller" and (not expected_ctrl or spec.controller != expected_ctrl):
        raise SemanticChoiceError("ETB sacrifice-unless-pay controller does not match expected controller")

    explicit_affected = effect.get("_affected_player") or getattr(context, "affected_player", None)
    if "_opponent_queue" not in effect and explicit_affected is not None:
        if type(explicit_affected) is not str or not explicit_affected:
            raise SemanticChoiceError("ETB sacrifice-unless-pay requires an authoritative opponent")
        return _prepare_single_opponent_choice(
            base_effect, effect, context, spec, explicit_affected,
        )

    active_seats = tuple(context.query.active_seats)
    if "_opponent_queue" not in effect:
        controller = getattr(context, "stack_controller", None) or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("ETB sacrifice-unless-pay requires an active controlling player")
        queue = _query_apnap_opponents(context.query, controller)
        decisions_acc: dict[str, dict[str, Any]] = {}
    else:
        controller = effect.get("_controller") or getattr(context, "stack_controller", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("ETB sacrifice-unless-pay continuation is missing controller")
        raw_queue = thaw_value(effect["_opponent_queue"])
        if not isinstance(raw_queue, (list, tuple)) or any(
            type(seat) is not str or not seat for seat in raw_queue
        ):
            raise SemanticChoiceError("ETB sacrifice-unless-pay opponent queue is malformed")
        queue = tuple(raw_queue)
        raw_acc = thaw_value(effect.get("_decisions_acc") or {})
        if not isinstance(raw_acc, Mapping):
            raise SemanticChoiceError("ETB sacrifice-unless-pay decisions accumulator is malformed")
        decisions_acc = {str(seat): dict(val) for seat, val in raw_acc.items()}

    while queue:
        current = queue[0]
        remaining = queue[1:]
        if current not in active_seats:
            queue = remaining
            continue
        eligible = _query_eligible_sacrifice_refs(
            context.query,
            player=current,
            permanent_type=spec.permanent_type,
        )
        if not eligible:
            decisions_acc[current] = {"pay": False, "selected_ref": None}
            queue = remaining
            continue
        context_actor = getattr(context, "actor", None)
        if context_actor != current:
            next_effect = FrozenMap({
                **base_effect,
                "player": current,
                "_controller": controller,
                "_opponent_queue": (current, *remaining),
                "_decisions_acc": decisions_acc,
            })
            return automatic_preparation(
                continuation_effect=FrozenMap(base_effect),
                reason=f"dispatching sacrifice-unless-pay choice to {current} in APNAP order",
                prepend_effects=(next_effect,),
            )
        return _prepare_single_opponent_choice(
            base_effect,
            effect,
            context,
            spec,
            current,
            extra_continuation={
                "_controller": controller,
                "_opponent_queue": remaining,
                "_decisions_acc": decisions_acc,
                "player": current,
            },
        )

    has_action = any(
        entry.get("pay") or entry.get("selected_ref") is not None
        for seat, entry in decisions_acc.items()
        if seat in active_seats
    )
    if has_action:
        return automatic_preparation(
            continuation_effect=FrozenMap(base_effect),
            reason="committing ETB sacrifice-unless-pay decisions in APNAP order",
            intent=_commit_apnap_decisions_intent(
                base_effect=base_effect,
                controller=controller,
                decisions_acc=decisions_acc,
                active_seats=active_seats,
                reason=getattr(context, "stack_label", OPERATION),
            ),
        )
    return automatic_preparation(
        continuation_effect=FrozenMap(base_effect),
        reason=f"no eligible {spec.permanent_type} to sacrifice for remaining opponents",
    )


def complete_etb_opponent_sacrifice_unless_pay(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate one opponent's sealed choice and advance APNAP queue or emit intent."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    apnap_mode = "_opponent_queue" in effect
    expected_keys = _APNAP_CONTINUATION_KEYS if apnap_mode else _SINGLE_CONTINUATION_KEYS
    if set(effect) != expected_keys:
        raise SemanticChoiceError("ETB sacrifice-unless-pay continuation is malformed")
    affected_player = effect["_affected_player"]
    if type(affected_player) is not str or not affected_player or effect["_choice_actor"] != affected_player:
        raise SemanticChoiceError("Only the affected opponent may complete this choice")
    if "actor" in response and response["actor"] != affected_player:
        raise SemanticChoiceError("Only the affected opponent may respond to this choice")
    if affected_player not in query.active_seats:
        raise SemanticChoiceError("ETB sacrifice-unless-pay opponent is no longer active")

    base_effect = {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]}
    spec = parse_etb_opponent_sacrifice_unless_pay_effect(
        base_effect,
        expected_controller=None,
    )
    frame = getattr(continuation, "semantic_frame", None)
    expected_ctrl = effect.get("_controller") or getattr(frame, "controller", None)
    if spec.controller != "$controller" and (not expected_ctrl or spec.controller != expected_ctrl):
        raise SemanticChoiceError("ETB sacrifice-unless-pay controller does not match expected controller")
    current = _query_eligible_sacrifice_refs(
        query,
        player=affected_player,
        permanent_type=spec.permanent_type,
    )
    if thaw_value(effect["_sacrifice_candidates"]) != thaw_value(current):
        raise SemanticChoiceError("ETB sacrifice-unless-pay candidates changed")

    selected = response.get("objects", ())
    legal = {ref for ref, _ in current}
    if (
        not isinstance(selected, (list, tuple))
        or len(selected) > 1
        or any(type(ref) is not str or ref not in legal for ref in selected)
    ):
        raise SemanticChoiceError("ETB sacrifice-unless-pay selection is outside its sealed bounds")

    payable = bool(effect["_payable"])
    if "pay" in response:
        raw_pay = response["pay"]
        if type(raw_pay) is not bool:
            raise SemanticChoiceError("Opponent payment decision must be a boolean")
        pay = raw_pay
    else:
        pay = bool(payable and not selected)

    if pay and not payable:
        raise SemanticChoiceError("Opponent cannot pay the required generic mana cost")
    if pay and selected:
        raise SemanticChoiceError("Opponent cannot both pay and sacrifice a permanent")
    if not pay and not selected and current:
        raise SemanticChoiceError("Opponent must pay or sacrifice an eligible permanent")

    if not apnap_mode:
        if not pay and not selected and not current:
            return SemanticChoiceCompletion()
        domain_effect = {
            "op": OPERATION,
            FIELD: VERSION,
            SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
            "affected_player": affected_player,
            "decisions": {
                affected_player: {
                    "pay": pay,
                    "selected_ref": selected[0] if selected else None,
                }
            },
        }
        return intent_completion(
            intent=DomainEffectIntent(
                actor=affected_player,
                operation=OPERATION,
                effect=domain_effect,
                reason=effect["_stack_label"],
            ),
        )

    controller = effect["_controller"]
    if type(controller) is not str or not controller:
        raise SemanticChoiceError("ETB sacrifice-unless-pay continuation is missing controller")
    raw_acc = thaw_value(effect["_decisions_acc"])
    if not isinstance(raw_acc, Mapping):
        raise SemanticChoiceError("ETB sacrifice-unless-pay decisions accumulator is malformed")
    decisions_acc = {str(seat): dict(val) for seat, val in raw_acc.items()}
    decisions_acc[affected_player] = {
        "pay": pay,
        "selected_ref": selected[0] if selected else None,
    }
    raw_queue = thaw_value(effect["_opponent_queue"])
    if not isinstance(raw_queue, (list, tuple)) or any(
        type(seat) is not str or not seat for seat in raw_queue
    ):
        raise SemanticChoiceError("ETB sacrifice-unless-pay opponent queue is malformed")
    remaining = tuple(raw_queue)
    active_seats = tuple(query.active_seats)
    while remaining:
        next_seat = remaining[0]
        rest = remaining[1:]
        if next_seat not in active_seats:
            remaining = rest
            continue
        next_eligible = _query_eligible_sacrifice_refs(
            query,
            player=next_seat,
            permanent_type=spec.permanent_type,
        )
        if not next_eligible:
            decisions_acc[next_seat] = {"pay": False, "selected_ref": None}
            remaining = rest
            continue
        next_effect = FrozenMap({
            "op": OPERATION,
            FIELD: VERSION,
            SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
            "player": next_seat,
            "_controller": controller,
            "_opponent_queue": (next_seat, *rest),
            "_decisions_acc": decisions_acc,
        })
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))

    return intent_completion(
        intent=_commit_apnap_decisions_intent(
            base_effect=base_effect,
            controller=controller,
            decisions_acc=decisions_acc,
            active_seats=active_seats,
            reason=effect["_stack_label"],
        ),
    )


__all__ = [
    "ACTIVE_ZONE",
    "DEPENDENCIES",
    "EVENT",
    "EtbOpponentSacrificeUnlessPayResult",
    "EtbOpponentSacrificeUnlessPaySpec",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "OpponentSacrificeUnlessPayOutcome",
    "SPEC_FIELD",
    "SUPPORTED_PERMANENT_TYPES",
    "TEMPLATE",
    "VARIANT",
    "VERSION",
    "apnap_opponents",
    "complete_etb_opponent_sacrifice_unless_pay",
    "controlled_matching_permanents",
    "eligible_sacrifice_candidates",
    "etb_opponent_sacrifice_unless_pay_effect",
    "etb_opponent_sacrifice_unless_pay_node_capabilities",
    "etb_opponent_sacrifice_unless_pay_runtime_dependencies",
    "parse_etb_opponent_sacrifice_unless_pay_effect",
    "prepare_etb_opponent_sacrifice_unless_pay",
    "resolve_etb_opponent_sacrifice_unless_pay",
]


def _plan_opponent_payments(host, opponents, raw_decisions, requirements, spec):
    from ..errors import GameRuleError
    planned: list[tuple[str, dict[str, Any], bool, dict[str, Any]]] = []
    for opponent in opponents:
        entry = _validate_decision_entry(opponent, raw_decisions.get(opponent, {}))
        payable = bool(host._cost_is_affordable(opponent, requirements))
        eligible = eligible_sacrifice_candidates(
            host,
            player=opponent,
            permanent_type=spec.permanent_type,
        )
        by_ref = {card.ref: card for card in eligible}
        if entry["pay"]:
            if not payable:
                raise GameRuleError(
                    f"Opponent {opponent} cannot pay {{{spec.generic_mana_cost}}}"
                )
            if entry["selected_ref"] is not None:
                raise GameRuleError(
                    f"Opponent {opponent} cannot both pay and select a permanent to sacrifice"
                )
        elif eligible:
            selected_ref = entry["selected_ref"]
            if selected_ref is None or selected_ref not in by_ref:
                raise GameRuleError(
                    f"Opponent {opponent} must select an eligible {spec.permanent_type} to sacrifice"
                )
        elif entry["selected_ref"] is not None:
            raise GameRuleError(
                f"Opponent {opponent} controls no eligible {spec.permanent_type} to sacrifice"
            )
        planned.append((opponent, entry, payable, by_ref))
    return planned
