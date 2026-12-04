"""Live Layer 6 grants from battlefield creatures and graveyard creature cards."""

from dataclasses import dataclass

from ...ability_fragments import canonical_ability_fragments, StaticComponentSpec
from ...carddb_characteristics import public_object_rules_names
from ...characteristic_read_frames import memoized_characteristic_read
from ...continuous_effect_model import Layer
from ...continuous_type_dependencies import live_dependency_effect_order
from ...replacement.face_status_copy import current_copy_history


BATTLEFIELD_CREATURE_ACTIVATION_GRANT_CAPABILITY = 'continuous.ability.battlefield_creature_activation_grant'
BATTLEFIELD_CREATURE_ACTIVATION_GRANT_HANDLER = 'ability.static.battlefield-creature-activation-grant.v1'
GRAVEYARD_CREATURE_ACTIVATION_GRANT_CAPABILITY = "continuous.ability.graveyard_creature_activation_grant"
GRAVEYARD_CREATURE_ACTIVATION_GRANT_HANDLER = "ability.static.graveyard-creature-activation-grant.v1"
OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY = "continuous.ability.opponent_creature_activation_grant"
OPPONENT_CREATURE_ACTIVATION_GRANT_HANDLER = "ability.static.opponent-creature-activation-grant.v1"
OPPONENT_CREATURE_ACTIVATION_PREFIX = "opponent-creature"

_CREATURE_GRANT_HANDLERS = {
    BATTLEFIELD_CREATURE_ACTIVATION_GRANT_HANDLER: BATTLEFIELD_CREATURE_ACTIVATION_GRANT_CAPABILITY,
    GRAVEYARD_CREATURE_ACTIVATION_GRANT_HANDLER: GRAVEYARD_CREATURE_ACTIVATION_GRANT_CAPABILITY,
    OPPONENT_CREATURE_ACTIVATION_GRANT_HANDLER: OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY,
}


def creature_activation_grant_descriptor(handler_id):
    return {"handler_id": handler_id, "schema_version": 1, "event": "characteristics.evaluate"}


def battlefield_activation_grant_descriptor():
    return creature_activation_grant_descriptor(BATTLEFIELD_CREATURE_ACTIVATION_GRANT_HANDLER)


def graveyard_activation_grant_descriptor():
    return creature_activation_grant_descriptor(GRAVEYARD_CREATURE_ACTIVATION_GRANT_HANDLER)


def opponent_activation_grant_descriptor():
    return creature_activation_grant_descriptor(OPPONENT_CREATURE_ACTIVATION_GRANT_HANDLER)


def is_opponent_acquired_activation(ability_id):
    if type(ability_id) is not str:
        return False
    parts = ability_id.split(":", 2)
    if len(parts) != 3 or parts[0] != OPPONENT_CREATURE_ACTIVATION_PREFIX:
        return False
    _, occurrence, original = parts
    return bool(original) and len(occurrence) == 24 and all(value in "0123456789abcdef" for value in occurrence)


@dataclass(frozen=True, slots=True)
class BattlefieldCreatureActivationGrantHandler:
    handler_id: str = BATTLEFIELD_CREATURE_ACTIVATION_GRANT_HANDLER
    schema_version: int = 1
    family: str = BATTLEFIELD_CREATURE_ACTIVATION_GRANT_CAPABILITY
    event: str = 'characteristics.evaluate'
    rule_references: tuple[str, ...] = ('201.2a', '201.5b', '602.2', '611.3b', '613.1f', '613.7a', '613.8a', '613.8b', '613.8c')
    capability_dependencies: tuple[str, ...] = (BATTLEFIELD_CREATURE_ACTIVATION_GRANT_CAPABILITY,)

    def validate(self, descriptor):
        from ...semantic_runtime.context import SemanticNodeError

        if (descriptor != creature_activation_grant_descriptor(self.handler_id)
                or type(descriptor.get("schema_version")) is not int):
            raise SemanticNodeError("A creature activation grant requires its closed static descriptor")

    def lower(self, descriptor, _context):
        # The canonical compiled source already contributes its StaticComponentSpec.
        # Materialization reads that component only after current Layer 6 applicability.
        self.validate(descriptor)
        return ()


@dataclass(frozen=True, slots=True)
class GraveyardCreatureActivationGrantHandler(BattlefieldCreatureActivationGrantHandler):
    handler_id: str = GRAVEYARD_CREATURE_ACTIVATION_GRANT_HANDLER
    family: str = GRAVEYARD_CREATURE_ACTIVATION_GRANT_CAPABILITY
    rule_references: tuple[str, ...] = ("113.6", "201.5b", "404.2", "602.1", "611.3b", "613.1f")
    capability_dependencies: tuple[str, ...] = (GRAVEYARD_CREATURE_ACTIVATION_GRANT_CAPABILITY,)


@dataclass(frozen=True, slots=True)
class OpponentCreatureActivationGrantHandler(BattlefieldCreatureActivationGrantHandler):
    handler_id: str = OPPONENT_CREATURE_ACTIVATION_GRANT_HANDLER
    family: str = OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY
    rule_references: tuple[str, ...] = ("113.7a", "201.5b", "602.1", "602.2", "609.4b", "611.3b", "613.1f", "613.8a")
    capability_dependencies: tuple[str, ...] = (OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY, "mana.spending.as_though")


def battlefield_grant_runtime_dependencies(program):
    declared = set(_CREATURE_GRANT_HANDLERS.values()).intersection(program.capability_dependencies)
    marked = tuple(row.get("handler_id") for row in program.handlers if row.get("handler_id") in _CREATURE_GRANT_HANDLERS)
    if not declared and not marked:
        return ()
    if (len(marked) != 1 or program.event != "characteristics.evaluate" or program.active_zone != "battlefield"
            or program.effects or program.target_schema is not None or program.event_condition is not None
            or program.cost_schema is not None or tuple(program.handlers) != (creature_activation_grant_descriptor(marked[0]),)
            or type(program.handlers[0].get("schema_version")) is not int or not program.ability_id.startswith("static:")):
        raise ValueError("A creature activation grant requires its exact battlefield static program")
    capability = _CREATURE_GRANT_HANDLERS[marked[0]]
    if declared - {capability}:
        raise ValueError("A creature activation grant changed its donor domain")
    if capability == OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY:
        return (capability, "mana.spending.as_though")
    return (capability,)


def _has_current_creature_grant(host, fragments, handler_id):
    return any(
        isinstance(fragment, StaticComponentSpec)
        and (program := host.semantics.get(fragment.semantic_key)) is not None
        and _CREATURE_GRANT_HANDLERS[handler_id] in program.capability_dependencies
        and tuple(program.handlers) == (creature_activation_grant_descriptor(handler_id),)
        and host.semantic_program_is_current_trusted(program)
        for fragment in fragments
    )


def _current_battlefield_grant_scopes(host, data):
    fragments = canonical_ability_fragments(data.get("ability_fragments", ()))
    return tuple(scope for scope, handler in (
        ("own", BATTLEFIELD_CREATURE_ACTIVATION_GRANT_HANDLER),
        ("opponent", OPPONENT_CREATURE_ACTIVATION_GRANT_HANDLER),
    ) if _has_current_creature_grant(host, fragments, handler))


def graveyard_creature_activated_abilities(host, recipient, fragments):
    from .query import bind_creature_donor_activations

    if (recipient.zone != "battlefield" or recipient.phased_out
            or not _has_current_creature_grant(host, fragments, GRAVEYARD_CREATURE_ACTIVATION_GRANT_HANDLER)):
        return ()
    abilities = []
    for seat in host.active_seats:
        for object_id in host.state.players[seat].zones["graveyard"]:
            donor = host.state.cards[object_id]
            if donor.zone != "graveyard" or donor.object_kind != "card" or donor.face_down:
                continue
            abilities.extend(bind_creature_donor_activations(
                host, donor, binding_identity=recipient.logical_object_id,
                ability_prefix="graveyard-creature", first_line_index=37_500 + len(abilities),
            ))
    return tuple(abilities)


@dataclass(frozen=True, slots=True)
class BattlefieldActivationGrant:
    effect_id: str
    timestamp: int
    donor_ids: tuple[str, ...]
    recipient_id: str
    scope: str
    characteristic_defining: bool = False


def _evaluate_battlefield_activation_grants(host):
    from .query import bind_donor_activation_catalog, current_activation_catalog, represented_donor_activation_catalog

    cards, names, concrete, grants = {}, {}, {}, []
    for controller in host.active_seats:
        for object_id in host.state.players[controller].zones["battlefield"]:
            card = host.state.cards[object_id]
            if card.zone != "battlefield" or card.controller != controller or card.phased_out:
                continue
            data = host._effective_card_data(card, maximum_layer=Layer.ABILITY)
            cards[object_id] = card
            names[object_id] = frozenset(public_object_rules_names(card, data))
            types, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
            if "creature" in types:
                catalog = current_activation_catalog(host, card, data)
                concrete[object_id] = tuple(represented_donor_activation_catalog(
                    host, card, catalog, types=types, subtypes=subtypes,
                ))
            for scope in _current_battlefield_grant_scopes(host, data):
                timestamp = max(card.zone_timestamp, current_copy_history(card).effective.timestamp)
                grants.append((object_id, timestamp, scope))

    effects = tuple(
        BattlefieldActivationGrant(
            receiver if scope == "own" else f"opponent:{receiver}", timestamp,
            tuple(donor for donor in concrete if donor != receiver and (
                (cards[donor].controller == cards[receiver].controller and names[receiver].isdisjoint(names[donor]))
                if scope == "own" else cards[donor].controller != cards[receiver].controller
            )),
            receiver, scope,
        )
        for receiver, timestamp, scope in grants
    )
    added = {}

    def dependencies_for(remaining):
        producing = {effect_id: effect.recipient_id for effect_id, effect in remaining.items()
                     if any(concrete[donor] for donor in effect.donor_ids)}
        return {effect_id: {key for key, recipient in producing.items() if recipient in effect.donor_ids}
                for effect_id, effect in remaining.items()}

    for effect in live_dependency_effect_order(effects, dependencies_for, []):
        recipient = cards[effect.recipient_id]
        prefix = "battlefield-creature" if effect.scope == "own" else OPPONENT_CREATURE_ACTIVATION_PREFIX
        first_line_index = 35_000 if effect.scope == "own" else 38_000
        abilities = []
        for donor in effect.donor_ids:
            abilities.extend(bind_donor_activation_catalog(
                cards[donor], concrete[donor], binding_identity=recipient.logical_object_id,
                ability_prefix=prefix, first_line_index=first_line_index + len(abilities),
            ))
        added.setdefault(effect.recipient_id, []).extend(abilities)
        if effect.recipient_id in concrete:
            concrete[effect.recipient_id] += tuple((ability, ability.builtin_semantic_key) for ability in abilities)
    return {recipient: tuple(abilities) for recipient, abilities in added.items()}


def battlefield_creature_activated_abilities(host, recipient, data):
    if (recipient.zone != "battlefield" or recipient.phased_out
            or not _current_battlefield_grant_scopes(host, data)):
        return ()
    group = memoized_characteristic_read(host, ("battlefield-creature-activations",),
                                        lambda: _evaluate_battlefield_activation_grants(host))
    return group.get(recipient.object_id, ())
