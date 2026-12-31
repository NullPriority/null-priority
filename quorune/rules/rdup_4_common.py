"""Shared helpers extracted across R-dup-4 rule modules."""

from __future__ import annotations

from collections.abc import Mapping

from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import nested_effects


def ordinal_program_dependencies(
    program,
    *,
    field: str,
    event: str,
    condition: dict,
    expected_instruction: dict,
    dependencies: tuple[str, ...],
    error_message: str,
) -> tuple[str, ...]:
    if not any(field in effect for effect in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != (event, "battlefield")
        or FrozenMap(program.event_condition or {}) != FrozenMap(condition)
        or not isinstance(program.ability_id, str)
        or not program.ability_id.startswith("trigger:")
        or program.handlers
        or program.trigger_limit is not None
        or program.target_schema is not None
        or program.cost_schema is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
        or tuple(program.effects) != (expected_instruction,)
        or type(program.effects[0][field]) is not int
    ):
        raise ValueError(error_message)
    return dependencies


def bind_ordinal_effects(
    host,
    item,
    effects,
    record_ordinal,
    *,
    field: str,
    event: str,
    error_message: str,
    program_dependencies_fn,
    branch_effects_fn,
    require_token: bool = False,
):
    if not any(field in effect for effect in nested_effects(effects)):
        return None
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = program_dependencies_fn(program) if program is not None else ()
        if (
            not required
            or not set(required).issubset(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.targets
            or item.context.get("event") != event
            or (require_token and item.context.get("token") is not True)
            or item.context.get("to") != "battlefield"
            or tuple(effects) != tuple(program.effects)
            or type(effects[0][field]) is not int
        ):
            raise ValueError(error_message)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    return branch_effects_fn(record_ordinal(host, item))


def validate_bound_trigger_program(
    host,
    item,
    effects,
    *,
    program_dependencies_fn,
    expected_effects: tuple[dict, ...],
    error_message: str,
):
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    try:
        required = program_dependencies_fn(program) if program is not None else ()
        if (
            not required
            or not set(required).issubset(program.capability_dependencies)
            or not host.semantic_program_is_current_trusted(program)
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or tuple(thaw_value(FrozenMap(eff)) for eff in effects) != expected_effects
        ):
            raise ValueError(error_message)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    return program


def free_cast_pairs(
    host,
    actor,
    cards,
    *,
    id_prefix: str,
    fingerprint_key: str = "identity",
    origin: str | None = None,
):
    from ..discover_model import discover_options_fingerprint
    from .casting.face_queries import offered_cast_methods
    from .casting.proposal import build_cast_offer

    rows = []
    for card in cards:
        card_origin = card.zone if origin is None else origin
        for method, face in offered_cast_methods(host, card):
            if method is not None:
                continue
            proposal = build_cast_offer(
                host,
                actor,
                card,
                face_name=face,
                resolving_payment="free",
                resolving_origin=card_origin,
            )
            if proposal.offer is None:
                continue
            offer = proposal.offer.to_dict(include_fingerprint=False)
            for price in offer["cost_options"]:
                canonical = {**price, "card": card.ref, "face": offer.get("face"), "from": card_origin}
                key = discover_options_fingerprint(({fingerprint_key: card.logical_object_id, "option": canonical},))
                rows.append(({**canonical, "id": f"{id_prefix}:{key}"}, canonical, card))
    return tuple(rows)


def execute_free_cast(
    host,
    *,
    actor,
    stack_ref: str,
    response,
    options_fingerprint: str,
    replacement_selections,
    pairs,
    payment_tag: str,
    changed_error: str,
    choice_error: str,
    post_error: str,
    origin: str | None = None,
):
    from ..discover_model import discover_options_fingerprint
    from .resolving_cast_payments import commit_resolving_cast

    if discover_options_fingerprint(public for public, _, _ in pairs) != options_fingerprint:
        raise GameRuleError(changed_error)
    submitted = thaw_value(response)
    matches = [
        (option, card)
        for public, option, card in pairs
        if submitted.get("cost_option") in (None, public["id"])
        and submitted.get("card", card.ref) == card.ref
        and submitted.get("face") in (None, option["face"])
        and (origin is not None or submitted.get("from") in (None, option["from"]))
    ]
    if (
        len(matches) != 1
        or submitted.get("cast_method") is not None
        or (origin is not None and submitted.get("from") not in (None, origin))
        or ("x" in submitted and (type(submitted["x"]) is not int or submitted["x"] != 0))
    ):
        raise GameRuleError(choice_error)
    option, card = matches[0]
    original = card.logical_object_id
    object_id = card.object_id
    submitted.update(card=card.ref, cost_option=option["id"], auto_pay=True, **{"from": option["from"]})
    if option["face"] is not None:
        submitted["face"] = option["face"]
    commit_resolving_cast(
        host,
        actor=actor,
        response=submitted,
        origin=option["from"],
        payment_id=f"{stack_ref}:{payment_tag}:{original}",
        replacement_selections=replacement_selections,
    )
    card = host.state.cards[object_id]
    if card.zone != "stack" or card.logical_object_id == original or card.controller != actor:
        raise GameRuleError(post_error)
    return card


def has_fixed_mana_price(cost, *, text: str = "{1}{W}", generic: int = 1, white: int = 1) -> bool:
    if not isinstance(cost, Mapping):
        return False
    expected = {
        "text": text,
        "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": generic, "R": 0, "U": 0, "W": white},
        "complex_symbols": [],
        "tap_source": False,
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
    return (
        thaw_value(cost) == expected
        and all(type(value) is int for value in cost["mana"].values())
        and all(
            type(cost[field]) is type(expected[field])
            for field in (
                "tap_source",
                "untap_source",
                "discard_source",
                "sacrifice_source",
                "exile_source",
                "life_payment",
                "energy_payment",
            )
        )
    )


def matching_activation_catalog(program) -> bool:
    if not program.handlers:
        return True
    if len(program.handlers) != 1:
        return False
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from ..semantic_runtime.context import SemanticNodeError

    try:
        ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    except SemanticNodeError:
        return False
    return (
        ability.builtin_semantic_key == program.key
        and not ability.mana_ability
        and ability.zones == ("battlefield",)
        and thaw_value(ability.target_schema) == program.target_schema
        and activated_ability_cost(ability) == program.cost_schema
    )


def is_closed_redirection_program(program, runtime_dependencies_fn) -> bool:
    try:
        required = runtime_dependencies_fn(program)
    except ValueError:
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)
