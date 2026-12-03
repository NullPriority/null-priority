"""Return the committed public destination cards of an exact opponent sacrifice."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap


EVENT = "permanent.sacrificed"
CAPABILITY = "zone.return.committed_opponent_sacrifice"
MECHANIC = "committed-opponent-nontoken-sacrifice-return"
ARRIVALS = "sacrificed_public_arrivals"
GRAVEYARD_ARRIVALS = "opponent_committed_graveyard_arrivals"
GRAVEYARD_VERSION = 2
COUNTERED_DEATH_VERSION = 3
COUNTERED_DEATH_EVENT = "creature.dies"
COUNTERED_DEATH_CAPABILITY = "zone.return.optional_opponent_countered_death"
COUNTERED_DEATH_VARIANT = "opponent_minus_counter_creature_death"
COUNTERED_DEATH_FIELD = "departing_creature_had_minus_counter"
_OPTIONAL_GRAVEYARD_VERSIONS = (GRAVEYARD_VERSION, COUNTERED_DEATH_VERSION)
GRAVEYARD_CAPABILITY = "zone.return.optional_opponent_sacrifice_or_discard"
GRAVEYARD_VARIANT = "opponent_sacrifice_or_permanent_discard"
GRAVEYARD_MECHANIC = "optional-opponent-committed-graveyard-return"
DISCARD_PERMANENT = "known_discarded_permanent"
VERSION = "sacrifice_return_version"
PUBLIC_DESTINATIONS = frozenset({"graveyard", "exile", "command"})
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_zone_change", "trigger.placement.apnap",
    "zone.composition.destination_result", "zone.change.destination_replacement",
    "attachment.aura.simple_object", "attachment.aura.typed_restriction",
)


@dataclass(frozen=True, slots=True)
class SacrificedCardArrival:
    object_id: str
    reference: str
    logical_object_id: str
    zone: str

    def __post_init__(self):
        if (any(type(value) is not str or not value for value in
                (self.object_id, self.reference, self.logical_object_id, self.zone))
                or self.zone not in PUBLIC_DESTINATIONS):
            raise ValueError("Sacrifice return requires an exact public card incarnation")

    def to_dict(self):
        return {
            "object_id": self.object_id, "reference": self.reference,
            "logical_object_id": self.logical_object_id, "zone": self.zone,
        }

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"object_id", "reference", "logical_object_id", "zone"}:
            raise ValueError("Sacrifice return has a malformed physical arrival")
        return cls(**value)

    def matches(self, card):
        return (card is not None and card.ref == self.reference and card.zone == self.zone
                and card.logical_object_id == self.logical_object_id and card.is_card_object and not card.is_token)


def condition():
    return {"all": [
        {"field": "previous_controller", "op": "ne", "value": "$source.controller"},
        {"field": "token", "op": "eq", "value": False},
    ]}


def instruction(version=1):
    field = GRAVEYARD_ARRIVALS if version in _OPTIONAL_GRAVEYARD_VERSIONS else ARRIVALS
    return {"op": "reanimate", VERSION: version, field: "$context." + field, "source": "$stack"}


def graveyard_option(version=GRAVEYARD_VERSION):
    return {"op": "offer_optional_effect", "player": "$controller", "effects": [instruction(version)]}


def countered_death_condition():
    return {"all": [
        {"field": "previous_controller", "op": "ne", "value": "$source.controller"},
        {"field": COUNTERED_DEATH_FIELD, "op": "eq", "value": True},
    ]}


def capture_countered_death_arrival(host, context, occurrence, parts):
    from ..counter_snapshot import permanent_counter_snapshot
    from ..event_card_return import committed_departure_arrivals
    from .event_subscriptions import event_has_capability_subscriber

    if not event_has_capability_subscriber(host, COUNTERED_DEATH_EVENT, COUNTERED_DEATH_CAPABILITY):
        return context
    counts = permanent_counter_snapshot(occurrence.previous_counters or {})
    has_counter = counts.get("-1/-1", 0) > 0
    arrivals = [
        SacrificedCardArrival(part.object_id, part.card_ref, part.current_logical_object_id, part.destination).to_dict()
        for part in committed_departure_arrivals(occurrence, parts, label="Countered-death return")
        if has_counter and part.card_object and not part.token and part.destination == "graveyard"
    ]
    return {**context, COUNTERED_DEATH_FIELD: has_counter, GRAVEYARD_ARRIVALS: arrivals}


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
            and effect["effects"][0].get(VERSION) in _OPTIONAL_GRAVEYARD_VERSIONS)


def uses_sacrifice_return(effect):
    return isinstance(effect, Mapping) and (VERSION in effect or ARRIVALS in effect)


def capture_sacrifice_arrivals(host, context, occurrence, parts):
    from ..event_card_return import committed_departure_arrivals
    from .event_subscriptions import event_has_capability_subscriber

    unrestricted = event_has_capability_subscriber(host, EVENT, CAPABILITY)
    graveyard_only = event_has_capability_subscriber(host, EVENT, GRAVEYARD_CAPABILITY)
    if occurrence.token or not (unrestricted or graveyard_only):
        return context
    arrivals = [
        SacrificedCardArrival(
            part.object_id, part.card_ref, part.current_logical_object_id, part.destination,
        ).to_dict()
        for part in committed_departure_arrivals(occurrence, parts, label="Sacrifice return")
        if part.card_object and not part.token and part.destination in PUBLIC_DESTINATIONS
    ]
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


def decode_sacrifice_arrivals(value):
    if not isinstance(value, (list, tuple)):
        raise ValueError("Sacrifice return requires committed arrivals from its exact occurrence")
    arrivals = tuple(SacrificedCardArrival.from_dict(row) for row in value)
    if len({row.object_id for row in arrivals}) != len(arrivals):
        raise ValueError("Sacrifice return cannot repeat a physical card")
    return arrivals


def validate_resolved(effect):
    version = effect.get(VERSION) if isinstance(effect, Mapping) else None
    expected = set(instruction(version))
    if (not isinstance(effect, Mapping) or not expected <= set(effect) <=
            expected | {"_replacement_selections", "_runtime_source", "_aura_target_refs"}
            or effect["op"] != "reanimate" or type(version) is not int or version not in (1, *_OPTIONAL_GRAVEYARD_VERSIONS)
            or type(effect["source"]) is not str or not effect["source"] or effect["source"].startswith("$")
            or not isinstance(effect.get("_replacement_selections", ()), (list, tuple))):
        raise ValueError("Sacrifice return requires its closed resolving instruction")
    field = GRAVEYARD_ARRIVALS if version in _OPTIONAL_GRAVEYARD_VERSIONS else ARRIVALS
    arrivals = decode_sacrifice_arrivals(effect[field])
    if version in _OPTIONAL_GRAVEYARD_VERSIONS and any(row.zone != "graveyard" for row in arrivals):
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
    if (target_schema is None and len(effects) == 1 and effects[0] == graveyard_option(COUNTERED_DEATH_VERSION)
            and type(effects[0]["effects"][0][VERSION]) is int):
        return (COUNTERED_DEATH_CAPABILITY, "effect.choice.optional_fixed",
                *tuple(value for value in DEPENDENCIES if value != CAPABILITY))
    if (target_schema is None and len(effects) == 1 and effects[0] == graveyard_option()
            and uses_graveyard_option(effects[0])
            and type(effects[0]["effects"][0][VERSION]) is int):
        return (GRAVEYARD_CAPABILITY, "trigger.subscription.fixed_multi_event", "effect.choice.optional_fixed",
                *tuple(value for value in DEPENDENCIES if value != CAPABILITY))
    return ()


def _graveyard_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE

    required = graveyard_node_capabilities(program.effects, program.target_schema)
    if COUNTERED_DEATH_CAPABILITY in required:
        if ((program.event, program.active_zone) != (COUNTERED_DEATH_EVENT, "battlefield")
                or FrozenMap(program.event_condition or {}) != FrozenMap(countered_death_condition())
                or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
            raise ValueError("Countered-death return must retain its exact original opponent death trigger")
        return required
    if (not required or (program.event, program.active_zone) != (EVENT, "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(graveyard_conditions())
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or not {"fixed_multi_event_subscription", CURRENT_ABILITY_FRAGMENT_COVERAGE} <= set(program.coverage)
            or "one_or_more_event_batch" in program.coverage):
        raise ValueError("Optional graveyard return must retain its two exact committed opponent events")
    return required


def program_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if ({GRAVEYARD_CAPABILITY, COUNTERED_DEATH_CAPABILITY} & set(program.capability_dependencies)
            or any(effect.get(VERSION) in _OPTIONAL_GRAVEYARD_VERSIONS
                   for effect in nested_effects((program.effects, program.handlers)))):
        return _graveyard_program_dependencies(program)
    if (CAPABILITY not in program.capability_dependencies
            and not any(uses_sacrifice_return(effect) for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    required = node_capabilities(program.effects, program.target_schema)
    if (not required or (program.event, program.active_zone) != (EVENT, "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(condition())
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or "one_or_more_event_batch" in program.coverage):
        raise ValueError("Sacrifice return requires its exact opponent nontoken occurrence")
    return required


def is_closed_sacrifice_return_program(program):
    try:
        required = program_dependencies(program)
    except (KeyError, TypeError, ValueError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def apply_sacrifice_return(host, effect, *, actor, reason):
    from ..entry_counters import capture_prospective_entry_characteristics
    from ..external_entry_state_model import PERMANENT_CARD_TYPES
    from ..zone_transitions import ZoneTransitionOwner

    try:
        arrivals = validate_resolved(effect)
        source = ResolutionEffectSource.from_effect(effect)
        item = next((item for item in host.state.stack if item.ref == source.stack_ref), None)
        graveyard = effect[VERSION] in _OPTIONAL_GRAVEYARD_VERSIONS
        field = GRAVEYARD_ARRIVALS if graveyard else ARRIVALS
        event = item.context.get("event") if item is not None else None
        qualifies = (effect[VERSION] in {1, GRAVEYARD_VERSION} and event == EVENT
                     and item.context.get("token") is False) or (
            effect[VERSION] == GRAVEYARD_VERSION and event == "card.discarded"
            and item.context.get(DISCARD_PERMANENT) is True
        ) or (
            effect[VERSION] == COUNTERED_DEATH_VERSION and event == COUNTERED_DEATH_EVENT
            and item.context.get(COUNTERED_DEATH_FIELD) is True
            and item.context.get("previous_controller") in host.state.players
            and item.context.get("previous_controller") != actor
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
