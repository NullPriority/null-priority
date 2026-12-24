"""Use ordinary cast prices to offer supported public Gift declarations."""

from collections.abc import Mapping

from ...gift_card_model import (
    GIFT_CARD_PROMISE_FIELD, GIFT_EXTRA_TURN_COST_FIELD, GiftCardPromise, GiftKind, GiftSpell,
    bind_gift_promise_target_schema, gift_target_matches,
)
from ...replacement.immutable import thaw_value
from ...compiler.gift_card_spells import (
    PERMANENT_GIFT_COST_FIELD, PERMANENT_GIFT_ETB_CONDITION, PERMANENT_GIFT_ETB_TEMPLATE,
    permanent_gift_etb_effect,
)
from ..gift_card_spells import GIFT_DESTRUCTION_COST_FIELD, gift_card_runtime_dependencies, gift_destruction_target_schema
from ..gift_fish_spells import gift_fish_runtime_dependencies, gift_fish_target_schema_for_program
from ..gift_counter_spells import gift_counter_runtime_dependencies, gift_counter_target_schema


def _permanent_gift_kind(program) -> GiftKind | None:
    """Validate a CR 702.174b permanent Gift ETB trigger program and return its GiftKind."""
    if program is None:
        return None
    cost = getattr(program, "cost_schema", None)
    provenance = getattr(program, "provenance", None) or {}
    has_cost = isinstance(cost, Mapping) and PERMANENT_GIFT_COST_FIELD in cost
    has_template = isinstance(provenance, Mapping) and provenance.get("template_id") == PERMANENT_GIFT_ETB_TEMPLATE
    if not has_cost and not has_template:
        return None
    if (not has_cost
            or set(cost) != {PERMANENT_GIFT_COST_FIELD}
            or not isinstance(cost[PERMANENT_GIFT_COST_FIELD], Mapping)):
        raise ValueError("Malformed permanent Gift ETB trigger cost schema")
    if (isinstance(provenance, Mapping)
            and "template_id" in provenance
            and provenance["template_id"] != PERMANENT_GIFT_ETB_TEMPLATE):
        raise ValueError("Malformed permanent Gift ETB trigger template")
    marker = cost[PERMANENT_GIFT_COST_FIELD]
    if (set(marker) != {"schema_version", "kind"}
            or type(marker.get("schema_version")) is not int
            or marker["schema_version"] != 1
            or type(marker.get("kind")) is not str):
        raise ValueError("Malformed permanent Gift ETB trigger marker")
    try:
        kind = GiftKind(marker["kind"])
    except ValueError as exc:
        raise ValueError("Unsupported permanent Gift kind") from exc
    if (getattr(program, "event", None) != "permanent.enter.self"
            or getattr(program, "active_zone", None) != "battlefield"
            or not gift_target_matches(
                thaw_value(getattr(program, "event_condition", None)),
                PERMANENT_GIFT_ETB_CONDITION,
            )
            or getattr(program, "target_schema", None) is not None
            or getattr(program, "handlers", ())
            or not gift_target_matches(
                tuple(thaw_value(getattr(program, "effects", ()))),
                (permanent_gift_etb_effect(kind),),
            )):
        raise ValueError("Malformed permanent Gift ETB trigger program")
    return kind


def _permanent_gift_program(host, oracle_id):
    """Return the unique trusted CR 702.174b subscription for an oracle ID, if present."""
    if not oracle_id:
        return None
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return None
    subscriptions = []
    for program in semantics.programs_for_oracle(
        oracle_id, active_zone="battlefield", event="permanent.enter.self",
    ):
        kind = _permanent_gift_kind(program)
        if kind is None:
            continue
        if not host.semantic_program_is_current_trusted(program):
            raise ValueError("The permanent lost its current Gift ETB trigger authority")
        subscriptions.append(program)
    if not subscriptions:
        return None
    if len(subscriptions) != 1:
        raise ValueError("Ambiguous permanent Gift ETB trigger programs")
    return subscriptions[0]


def permanent_gift_etb_kind_for_oracle(host, oracle_id: str | None) -> GiftKind | None:
    return _permanent_gift_kind(_permanent_gift_program(host, oracle_id))


def _gift_cost_program(host, program, card):
    # A permanent's trigger declares its optional price, but never resolves as its spell.
    if program is not None or card is None:
        return program
    return _permanent_gift_program(host, card.oracle_id)


def permanent_gift_promise_for_stack_item(host, item) -> GiftCardPromise | None:
    """Authorize a permanent spell's declared Gift promise via its trusted ETB trigger."""
    if (type(item.controller) is not str or item.controller not in host.active_seats
            or item.controller not in host.state.players
            or item.kind not in {"spell", "spell_copy"}):
        raise ValueError("A resolving permanent Gift requires an active spell controller")
    card_object_id = getattr(item, "card_object_id", None)
    cards = getattr(host.state, "cards", None)
    card = cards.get(card_object_id) if card_object_id and isinstance(cards, Mapping) else None
    if card is None:
        return None
    kind = permanent_gift_etb_kind_for_oracle(host, card.oracle_id)
    if kind is None:
        return None
    promise = GiftCardPromise.from_dict(item.context.get(GIFT_CARD_PROMISE_FIELD))
    promise.active_recipient(host)
    return promise


def _gift_variant(program) -> GiftSpell | None:
    from ..gift_graveyard_spells import runtime_dependencies

    if _permanent_gift_kind(program) is not None:
        raise ValueError("Permanent Gift requires an entry trigger, not inline spell resolution")

    if runtime_dependencies(program):
        return GiftSpell.GRAVEYARD
    if gift_fish_runtime_dependencies(program):
        return GiftSpell.FISH
    if gift_counter_runtime_dependencies(program):
        return GiftSpell.COUNTER
    if program is not None and gift_card_runtime_dependencies(program):
        if program.event == "permanent.enter.self":
            return None
        if GIFT_DESTRUCTION_COST_FIELD in program.cost_schema:
            return GiftSpell.DESTRUCTION
        return GiftSpell.EXTRA_TURN if GIFT_EXTRA_TURN_COST_FIELD in program.cost_schema else GiftSpell.PROTECTION
    cost = getattr(program, "cost_schema", None)
    if isinstance(cost, Mapping) and any(isinstance(key, str) and key.startswith("gift_") for key in cost):
        # An unrecognized Gift cost must not silently become an ordinary free decline.
        raise ValueError("Unsupported Gift cost program")
    return None


def _gift_target_branch(program, variant, promised):
    if variant is GiftSpell.FISH:
        return gift_fish_target_schema_for_program(program, promised)
    if variant is GiftSpell.GRAVEYARD:
        from ..gift_graveyard_spells import target_schema_for_program

        return target_schema_for_program(program, promised)
    if variant is GiftSpell.COUNTER:
        return gift_counter_target_schema(promised)
    if variant is GiftSpell.DESTRUCTION:
        return gift_destruction_target_schema(promised)
    return None


def bind_declared_gift_targets(program, item, variant: GiftSpell):
    """Selection, instruction release and event discovery share the same branch check."""
    return bind_gift_promise_target_schema(
        item, unpromised=_gift_target_branch(program, variant, False),
        promised=_gift_target_branch(program, variant, True),
    )


def _gift_opponents(host, seat):
    """Use the same active, distinct player identities for offers and payment."""
    players = host.state.players
    if seat not in host.active_seats or seat not in players:
        raise ValueError("The Gift caster is no longer active")
    return tuple(dict.fromkeys(
        player for player in host.active_seats if player != seat and player in players
    ))


def expand_gift_card_costs(host, seat, program, options, *, suppress_source_costs, card=None):
    if suppress_source_costs:
        return options
    try:
        program = _gift_cost_program(host, program, card)
        if program is None:
            return options
        permanent_kind = _permanent_gift_kind(program)
        if permanent_kind is not None:
            variant = None
            label_kind = permanent_kind
        else:
            variant = _gift_variant(program)
            if variant is None:
                return options
            label_kind = variant.kind
        recipients = _gift_opponents(host, seat)
    except ValueError:
        return []
    if not host.semantic_program_is_current_trusted(program):
        return []
    result = []
    for option in options:
        # Expanding an already declared price would overwrite its promise.
        if GIFT_CARD_PROMISE_FIELD in option:
            return []
        result.append(_gift_option(option, None, variant=variant, kind=label_kind, program=program))
        result.extend(
            _gift_option(option, recipient, variant=variant, kind=label_kind, program=program)
            for recipient in recipients
        )
    try:
        for choice in result:
            _selected_gift(choice)
    except ValueError:
        return []
    return result


def _gift_option(option, recipient, *, variant, program, kind=None):
    choice = {**option, GIFT_CARD_PROMISE_FIELD: GiftCardPromise(recipient).to_dict()}
    branch = _gift_target_branch(program, variant, recipient is not None) if variant is not None else None
    if branch is not None:
        choice["target_schema"] = branch
    if recipient is not None:
        label = kind.value if kind is not None else variant.kind.value
        choice.update(id=f"{option['id']}+gift:{recipient}",
                      label=f"{option.get('label') or 'Cast'} and promise {label} to {recipient}")
    return choice


def _selected_gift(option):
    """Keep payment and stack context tied to the same public price selection."""
    promise = GiftCardPromise.from_dict(option.get(GIFT_CARD_PROMISE_FIELD))
    price = option.get("id")
    if type(price) is not str or not price:
        raise ValueError("Missing Gift price identity")
    # Other cost owners can append modifiers after the Gift component.
    gifts = [part for part in price.split("+")[1:] if part.startswith("gift:")]
    expected = [] if promise.recipient is None else [f"gift:{promise.recipient}"]
    if gifts != expected:
        raise ValueError("The Gift price differs from the declared opponent")
    return promise


def validate_gift_commit(host, seat, program, option, *, card=None):
    if GIFT_CARD_PROMISE_FIELD in option:
        program = _gift_cost_program(host, program, card)
    permanent_kind = _permanent_gift_kind(program)
    if permanent_kind is not None:
        recipients = _gift_opponents(host, seat)
        if not host.semantic_program_is_current_trusted(program):
            raise ValueError("The permanent lost its current Gift authority")
        promise = _selected_gift(option)
        if promise.recipient is not None and promise.recipient not in recipients:
            raise ValueError("The Gift recipient is no longer an active opponent")
        return
    variant = _gift_variant(program)
    if variant is None:
        if GIFT_CARD_PROMISE_FIELD in option:
            raise ValueError("The spell has no closed Gift declaration")
        return
    recipients = _gift_opponents(host, seat)
    if not host.semantic_program_is_current_trusted(program):
        raise ValueError("The spell lost its current Gift authority")
    promise = _selected_gift(option)
    if promise.recipient is not None and promise.recipient not in recipients:
        raise ValueError("The Gift recipient is no longer an active opponent")
    branch = _gift_target_branch(program, variant, promise.recipient is not None)
    if not gift_target_matches(option.get("target_schema"), branch):
        raise ValueError("The selected target domain differs from the Gift promise")


def gift_card_context(option):
    if GIFT_CARD_PROMISE_FIELD not in option:
        return {}
    promise = _selected_gift(option)
    return {GIFT_CARD_PROMISE_FIELD: promise.to_dict()}


def resolving_spell_gift(host, item) -> tuple[GiftSpell, GiftCardPromise]:
    """Read an original declaration only at the successful resolution boundary."""
    program = host.semantics.get(item.semantic_key)
    variant = _gift_variant(program)
    if (
        type(item.controller) is not str or item.controller not in host.active_seats
        or item.controller not in host.state.players
        or item.kind not in {"spell", "spell_copy"} or item.context.get("targets_revalidated") is not True
        or not host.state.stack or host.state.stack[-1] is not item
        or variant is None or not host.semantic_program_is_current_trusted(program)
    ):
        raise ValueError("A resolving Gift requires its original trusted spell and revalidated targets")
    promise = GiftCardPromise.from_dict(item.context.get(GIFT_CARD_PROMISE_FIELD))
    bind_declared_gift_targets(program, item, variant)
    promise.active_recipient(host)
    return variant, promise


def resolving_spell_gift_promise(host, item):
    """Occurrence discovery uses the same authorization as instruction release."""
    return resolving_spell_gift(host, item)[1]
