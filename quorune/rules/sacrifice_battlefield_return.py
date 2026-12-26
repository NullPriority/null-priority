"""Public arrivals of committed sacrifices for triggered and paid returns."""

from collections.abc import Mapping
from contextvars import ContextVar
from dataclasses import dataclass

from .dependency_validators import has_plain_battlefield_event
from .scope_store_common import resolving_stack_item
from .rdup_5_common import is_closed_native_program
from ..delayed_object_model import (
    PAID_RETURN_CAPABILITY, PAID_RETURN_CONTEXT, PAID_RETURN_PRICE, PAID_RETURN_TEMPLATE,
    PUBLIC_SACRIFICE_DESTINATIONS as PUBLIC_DESTINATIONS, PaidSacrificeReceipt, SacrificedCardArrival,
    decode_sacrifice_arrivals, delayed_object_node_capabilities, is_paid_sacrifice_return,
)
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap


EVENT = "permanent.sacrificed"
CAPABILITY = "zone.return.committed_opponent_sacrifice"
MECHANIC = "committed-opponent-nontoken-sacrifice-return"
ARRIVALS = "sacrificed_public_arrivals"
GRAVEYARD_ARRIVALS = "opponent_committed_graveyard_arrivals"
GRAVEYARD_VERSION = 2
GRAVEYARD_CAPABILITY = "zone.return.optional_opponent_sacrifice_or_discard"
GRAVEYARD_VARIANT = "opponent_sacrifice_or_permanent_discard"
GRAVEYARD_MECHANIC = "optional-opponent-committed-graveyard-return"
DISCARD_PERMANENT = "known_discarded_permanent"
VERSION = "sacrifice_return_version"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "zone.composition.destination_result", "zone.change.destination_replacement",
    "attachment.aura.simple_object", "attachment.aura.typed_restriction",
)


def condition():
    return {"all": [
        {"field": "previous_controller", "op": "ne", "value": "$source.controller"},
        {"field": "token", "op": "eq", "value": False},
    ]}


def instruction(version=1):
    field = GRAVEYARD_ARRIVALS if version == GRAVEYARD_VERSION else ARRIVALS
    return {"op": "reanimate", VERSION: version, field: "$context." + field, "source": "$stack"}


def graveyard_option():
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [instruction(GRAVEYARD_VERSION)]}


def graveyard_conditions():
    from .event_subscriptions import FixedEventSubscription, fixed_event_subscription_condition

    return fixed_event_subscription_condition((
        FixedEventSubscription(EVENT, condition()),
        FixedEventSubscription("card.discarded", {"all": [
            {"field": "previous_controller", "op": "ne", "value": "$source.controller"},
            {"field": DISCARD_PERMANENT, "op": "eq", "value": True},
        ]}),
    ))


def uses_graveyard_option(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "offer_optional_effect"
            and isinstance(effect.get("effects"), (list, tuple))
            and len(effect["effects"]) == 1 and isinstance(effect["effects"][0], Mapping)
            and effect["effects"][0].get(VERSION) == GRAVEYARD_VERSION)


def uses_sacrifice_return(effect):
    return isinstance(effect, Mapping) and (VERSION in effect or ARRIVALS in effect)


def _public_sacrifice_parts(occurrence, parts):
    from ..event_card_return import committed_departure_arrivals

    return tuple((SacrificedCardArrival(
        part.object_id, part.card_ref, part.current_logical_object_id, part.destination,
    ), part.owner) for part in committed_departure_arrivals(occurrence, parts, label="Sacrifice return")
        if part.card_object and not part.token and part.destination in PUBLIC_DESTINATIONS)


def paid_return_price_is_closed(cost):
    from ..object_predicate import ObjectQuerySpec
    from .activation.paid_characteristic_price import activation_creature_sacrifice_choice

    if not isinstance(cost, Mapping) or cost.get("text") != PAID_RETURN_PRICE:
        return False
    choice = activation_creature_sacrifice_choice(cost)
    expected = ObjectQuerySpec(zones=("battlefield",), controller="$actor", types_all=("creature",),
                               token=False, known_to_actor=True)
    return (choice is not None and choice.another and cost["tap_source"] is False
            and {k: v for k, v in cost["mana"].items() if v} == {"GENERIC": 4}
            and choice.fixed_zone_change_cost().predicate == expected)


def paid_sacrifice_return_program_dependencies(program):
    if (PAID_RETURN_CAPABILITY not in program.capability_dependencies
            and (getattr(program, "provenance", None) or {}).get("template_id") != PAID_RETURN_TEMPLATE
            and not any(is_paid_sacrifice_return(effect) for effect in program.effects)):
        return ()
    from ..compiler.activated_costs import activated_ability_cost
    from ..compiler.delayed_object_templates import paid_sacrifice_return_template
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    required = delayed_object_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (PAID_RETURN_CAPABILITY not in required or (program.event, program.active_zone) != ("activate", "battlefield")
            or program.provenance.get("template_id") != PAID_RETURN_TEMPLATE
            or program.event_condition is not None or program.trigger_limit is not None
            or len(program.handlers) != 1 or not paid_return_price_is_closed(program.cost_schema)):
        raise ValueError("A paid return requires a nontargeted battlefield activation with its original price")
    ability, = activated_abilities_from_descriptors(program.handlers)
    if (not ability.compiled_cost or ability.builtin_semantic_key != program.key or ability.target_schema is not None
            or paid_sacrifice_return_template(ability, ability.effect_text, public_timing=None) is None
            or FrozenMap(activated_ability_cost(ability)) != FrozenMap(program.cost_schema)):
        raise ValueError("The activation and paid return disagree")
    return required


def is_closed_paid_sacrifice_return(program):
    from .rdup_4_common import is_closed_redirection_program

    return is_closed_redirection_program(program, paid_sacrifice_return_program_dependencies)


@dataclass(slots=True)
class _PaidDeparture:
    state: object
    subject: str
    incarnation: str
    actor: str
    parts: tuple[tuple[SacrificedCardArrival, str], ...] | None = None


# A transaction may be retried for a replacement decision. Never persist a speculative selection.
_PAYMENT: ContextVar[_PaidDeparture | None] = ContextVar("paid_sacrifice_departure", default=None)


def pay_delayed_sacrifice(host, proposal, source, ability, response):
    program = host.semantics.get(proposal.semantic_key)
    fields = [key for key in ("cost_cards", "cost_objects") if key in response]
    refs = response.get(fields[0]) if len(fields) == 1 else None
    if (program is None or not host.semantic_program_is_current_trusted(program)
            or not is_closed_paid_sacrifice_return(program)
            or not isinstance(refs, (list, tuple)) or len(refs) != 1 or type(refs[0]) is not str):
        raise GameRuleError("The delayed return requires its original activation and one selected sacrifice")
    card = host._resolve_object(proposal.seat, refs[0], zones={"battlefield"}, controlled_only=True)
    if card.object_id == source.object_id or card.is_token:
        raise GameRuleError("Sacrifice another nontoken creature")
    capture = _PaidDeparture(host.state, card.object_id, card.logical_object_id, proposal.seat)
    source_identity = source.logical_object_id
    token = _PAYMENT.set(capture)
    try:
        paid = host._pay_ability_choice_costs(proposal.seat, source, ability, response)
    finally:
        _PAYMENT.reset(token)
    if list(paid) != [capture.subject] or capture.parts is None:
        raise GameRuleError("No matching committed sacrifice for this payment")
    receipt = PaidSacrificeReceipt(
        source.object_id, source_identity, proposal.seat, program.key,
        capture.subject, capture.incarnation, refs[0], tuple(row for row, _ in capture.parts),
        tuple(owner for _, owner in capture.parts),
    )
    return paid, (PAID_RETURN_CONTEXT, receipt.to_dict())


def capture_sacrifice_arrivals(host, context, occurrence, parts):
    from .event_subscriptions import event_has_capability_subscriber

    unrestricted = event_has_capability_subscriber(host, EVENT, CAPABILITY)
    graveyard_only = event_has_capability_subscriber(host, EVENT, GRAVEYARD_CAPABILITY)
    capture = _PAYMENT.get()
    paying = (capture is not None and capture.state is host.state and capture.subject == occurrence.object_id
              and capture.incarnation == occurrence.previous_logical_object_id
              and capture.actor == occurrence.previous_controller)
    if occurrence.token or not (unrestricted or graveyard_only or paying):
        return context
    public = _public_sacrifice_parts(occurrence, parts)
    if paying:
        if capture.parts is not None:
            raise GameRuleError("A selected sacrifice cannot depart twice")
        capture.parts = public
    if not (unrestricted or graveyard_only):
        return context
    arrivals = [row.to_dict() for row, _ in public]
    return {**context, **({ARRIVALS: arrivals} if unrestricted else {}),
            **({GRAVEYARD_ARRIVALS: [row for row in arrivals if row["zone"] == "graveyard"]}
               if graveyard_only else {})}


def capture_discard_graveyard_arrival(host, card, context, occurrence):
    from ..external_entry_state_model import PERMANENT_CARD_TYPES
    from ..zone_transition_model import PUBLIC_ZONES
    from .event_subscriptions import event_has_capability_subscriber

    # The closed two-event program is indexed under its primary sacrifice event.
    if not event_has_capability_subscriber(host, EVENT, GRAVEYARD_CAPABILITY):
        return context
    known_permanent = (
        occurrence.card_object and not occurrence.token
        and (occurrence.discard_was_revealed or (occurrence.destination in PUBLIC_ZONES and not card.face_down))
        and bool(set(context.get("types", ())) & PERMANENT_CARD_TYPES)
    )
    arrivals = []
    if known_permanent and occurrence.destination == "graveyard":
        arrivals.append(SacrificedCardArrival(
            occurrence.object_id, occurrence.card_ref, occurrence.current_logical_object_id, "graveyard",
        ).to_dict())
    return {**context, DISCARD_PERMANENT: known_permanent, GRAVEYARD_ARRIVALS: arrivals}


def graveyard_effect_available(effect, query):
    from ..external_entry_state_model import PERMANENT_CARD_TYPES

    for row in validate_resolved(effect):
        current = query.object(row.reference, zones=("graveyard",))
        if (current is not None and current.logical_object_id == row.logical_object_id
                and current.owner in query.active_seats and bool(set(current.types) & PERMANENT_CARD_TYPES)):
            return True
    return False


def validate_resolved(effect):
    version = effect.get(VERSION) if isinstance(effect, Mapping) else None
    expected = set(instruction(version))
    if (not isinstance(effect, Mapping) or not expected <= set(effect) <=
            expected | {"_replacement_selections", "_runtime_source", "_aura_target_refs"}
            or effect["op"] != "reanimate" or type(version) is not int or version not in (1, GRAVEYARD_VERSION)
            or type(effect["source"]) is not str or not effect["source"] or effect["source"].startswith("$")
            or not isinstance(effect.get("_replacement_selections", ()), (list, tuple))):
        raise ValueError("Sacrifice return requires its closed resolving instruction")
    field = GRAVEYARD_ARRIVALS if version == GRAVEYARD_VERSION else ARRIVALS
    arrivals = decode_sacrifice_arrivals(effect[field])
    if version == GRAVEYARD_VERSION and any(row.zone != "graveyard" for row in arrivals):
        raise ValueError("The optional return requires committed graveyard arrivals")
    selections = effect.get("_aura_target_refs", {})
    if (not isinstance(selections, Mapping) or not set(selections) <= {row.object_id for row in arrivals}
            or any(type(ref) is not str or not ref for ref in selections.values())):
        raise ValueError("Sacrifice return Aura choices require their original public cards")
    return arrivals


def node_capabilities(effects, target_schema):
    if (target_schema is None and len(effects) == 1 and effects[0] == instruction()
            and type(effects[0].get(VERSION)) is int):
        return DEPENDENCIES
    return ()


def graveyard_node_capabilities(effects, target_schema):
    if (target_schema is None and len(effects) == 1 and effects[0] == graveyard_option()
            and uses_graveyard_option(effects[0])
            and type(effects[0]["effects"][0][VERSION]) is int):
        return (GRAVEYARD_CAPABILITY, "trigger.subscription.fixed_multi_event", "effect.choice.optional_fixed",
                *tuple(value for value in DEPENDENCIES if value != CAPABILITY))
    return ()


def _graveyard_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = graveyard_node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != (EVENT, "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(graveyard_conditions())
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or not {"fixed_multi_event_subscription", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or "one_or_more_event_batch" in program.coverage):
        raise ValueError("Optional graveyard return must retain its two exact committed opponent events")
    return required


def program_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if (GRAVEYARD_CAPABILITY in getattr(program, "capability_dependencies", ())
            or any(effect.get(VERSION) == GRAVEYARD_VERSION for effect in nested_effects((program.effects, program.handlers)))):
        return _graveyard_program_dependencies(program)
    if (CAPABILITY not in program.capability_dependencies
            and not any(uses_sacrifice_return(effect) for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = node_capabilities(program.effects, program.target_schema)
    if (not required or not has_plain_battlefield_event(program, EVENT, condition())
            or "one_or_more_event_batch" in program.coverage):
        raise ValueError("Sacrifice return requires its exact opponent nontoken occurrence")
    return required


def is_closed_sacrifice_return_program(program):
    return is_closed_native_program(program_dependencies, program)


def apply_sacrifice_return(host, effect, *, actor, reason):
    from ..entry_counters import capture_prospective_entry_characteristics
    from ..external_entry_state_model import PERMANENT_CARD_TYPES
    from ..zone_transitions import ZoneTransitionOwner

    try:
        arrivals = validate_resolved(effect)
        source, item = resolving_stack_item(host, effect)
        graveyard = effect[VERSION] == GRAVEYARD_VERSION
        field = GRAVEYARD_ARRIVALS if graveyard else ARRIVALS
        event = item.context.get("event") if item is not None else None
        qualifies = (event == EVENT and item.context.get("token") is False) or (
            graveyard and event == "card.discarded" and item.context.get(DISCARD_PERMANENT) is True
        )
        if (item is None or item.controller != actor or not qualifies
                or item.context.get("currently_resolving") is not True or effect["source"] != item.ref
                or decode_sacrifice_arrivals(item.context.get(field)) != arrivals):
            raise ValueError("Sacrifice return lost the resolving trigger and its original public arrivals")
    except (KeyError, TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc

    cards = []
    for row in arrivals:
        card = host.state.cards.get(row.object_id)
        if not row.matches(card) or card.owner not in host.active_seats:
            continue
        _, type_line = capture_prospective_entry_characteristics(host, card=card, enter_face=None)
        if host._type_parts(type_line)[0] & PERMANENT_CARD_TYPES:
            cards.append(card)
    if not cards:
        return ()
    controllers = {card.object_id: actor for card in cards}
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        tuple((card.object_id, "battlefield") for card in cards), reason=reason, tapped=False,
        destination_controllers=controllers, putting_players=controllers,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
        aura_target_refs=effect.get("_aura_target_refs"),
    )
    return tuple(card.ref for card in moved if card.zone == "battlefield")
