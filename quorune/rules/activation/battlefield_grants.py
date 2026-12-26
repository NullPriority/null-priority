"""Live Layer 6 activated ability grants from battlefield and graveyard objects."""

from dataclasses import dataclass
from json import dumps

from ...ability_fragments import canonical_ability_fragments, StaticComponentSpec
from ...carddb_characteristics import public_object_rules_names, same_rules_name
from ...characteristic_read_frames import memoized_characteristic_read
from ...continuous_effect_model import Layer
from ...continuous_type_dependencies import live_dependency_effect_order



BATTLEFIELD_CREATURE_ACTIVATION_GRANT_CAPABILITY = 'continuous.ability.battlefield_creature_activation_grant'
BATTLEFIELD_CREATURE_ACTIVATION_GRANT_HANDLER = 'ability.static.battlefield-creature-activation-grant.v1'
GRAVEYARD_CREATURE_ACTIVATION_GRANT_CAPABILITY = "continuous.ability.graveyard_creature_activation_grant"
GRAVEYARD_CREATURE_ACTIVATION_GRANT_HANDLER = "ability.static.graveyard-creature-activation-grant.v1"
CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_CAPABILITY = "continuous.ability.controller_graveyard_artifact_activation_grant"
CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_HANDLER = "ability.static.controller-graveyard-artifact-activation-grant.v1"
CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_TEMPLATE = "controller-graveyard-artifact-activation-grant-v1"
OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY = "continuous.ability.opponent_creature_activation_grant"
OPPONENT_CREATURE_ACTIVATION_GRANT_HANDLER = "ability.static.opponent-creature-activation-grant.v1"
OPPONENT_CREATURE_ACTIVATION_PREFIX = "opponent-creature"

_CREATURE_GRANT_HANDLERS = {
    BATTLEFIELD_CREATURE_ACTIVATION_GRANT_HANDLER: BATTLEFIELD_CREATURE_ACTIVATION_GRANT_CAPABILITY,
    GRAVEYARD_CREATURE_ACTIVATION_GRANT_HANDLER: GRAVEYARD_CREATURE_ACTIVATION_GRANT_CAPABILITY,
    CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_HANDLER: CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_CAPABILITY,
    OPPONENT_CREATURE_ACTIVATION_GRANT_HANDLER: OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY,
}


def creature_activation_grant_descriptor(handler_id):
    return {"handler_id": handler_id, "schema_version": 1, "event": "characteristics.evaluate"}


def _exact_grant(descriptor, handler_id):
    return (descriptor == creature_activation_grant_descriptor(handler_id)
            and type(descriptor.get("schema_version")) is int)


def battlefield_activation_grant_descriptor():
    return creature_activation_grant_descriptor(BATTLEFIELD_CREATURE_ACTIVATION_GRANT_HANDLER)


def graveyard_activation_grant_descriptor():
    return creature_activation_grant_descriptor(GRAVEYARD_CREATURE_ACTIVATION_GRANT_HANDLER)


def controller_graveyard_artifact_grant_descriptor():
    return creature_activation_grant_descriptor(CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_HANDLER)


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

        if not _exact_grant(descriptor, self.handler_id):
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
class ControllerGraveyardArtifactActivationGrantHandler(BattlefieldCreatureActivationGrantHandler):
    handler_id: str = CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_HANDLER
    family: str = CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_CAPABILITY
    rule_references: tuple[str, ...] = ("113.3b", "113.6", "113.7a", "201.5b", "404.2", "602.5c", "611.3b", "613.1f")
    capability_dependencies: tuple[str, ...] = (CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_CAPABILITY,)


@dataclass(frozen=True, slots=True)
class OpponentCreatureActivationGrantHandler(BattlefieldCreatureActivationGrantHandler):
    handler_id: str = OPPONENT_CREATURE_ACTIVATION_GRANT_HANDLER
    family: str = OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY
    rule_references: tuple[str, ...] = ("113.7a", "201.5b", "602.1", "602.2", "609.4b", "611.3b", "613.1f", "613.8a")
    capability_dependencies: tuple[str, ...] = (OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY, "mana.spending.as_though")


def battlefield_grant_runtime_dependencies(program):
    declared = set(_CREATURE_GRANT_HANDLERS.values()).intersection(program.capability_dependencies)
    marked = tuple(row.get("handler_id") for row in program.handlers if row.get("handler_id") in _CREATURE_GRANT_HANDLERS)
    artifact_template = program.provenance.get("template_id") == CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_TEMPLATE
    if not declared and not marked and not artifact_template:
        return ()
    if (len(marked) != 1 or program.event != "characteristics.evaluate" or program.active_zone != "battlefield"
            or program.effects or program.target_schema is not None or program.event_condition is not None
            or program.cost_schema is not None or len(program.handlers) != 1
            or not _exact_grant(program.handlers[0], marked[0]) or not program.ability_id.startswith("static:")):
        raise ValueError("A creature activation grant requires its exact battlefield static program")
    capability = _CREATURE_GRANT_HANDLERS[marked[0]]
    if declared - {capability} or artifact_template != (capability == CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_CAPABILITY):
        raise ValueError("A creature activation grant changed its donor domain")
    if capability == OPPONENT_CREATURE_ACTIVATION_GRANT_CAPABILITY:
        return (capability, "mana.spending.as_though")
    return (capability,)


def _grant_instances(host, fragments, handler_id):
    # Native grants retain saved action IDs. Acquired components carry
    # the Layer 6 timestamp and an ordinal local to identical components.
    counts = {}
    for fragment in fragments:
        if not isinstance(fragment, StaticComponentSpec):
            continue
        program = host.semantics.get(fragment.semantic_key)
        if (program is None or _CREATURE_GRANT_HANDLERS[handler_id] not in program.capability_dependencies
                or len(program.handlers) != 1 or not _exact_grant(program.handlers[0], handler_id)
                or not host.semantic_program_is_current_trusted(program)):
            continue
        stamp = fragment.grant_timestamp
        key = (fragment.semantic_key if stamp is not None else None, stamp)
        index = counts.get(key, 0)
        counts[key] = index + 1
        yield stamp, (None if key == (None, None) and not index else (*key, index))


def _grant_binding(origin, donor, instance):
    binding = origin.binding(donor)
    return binding if instance is None else dumps(("component-v1", binding, instance), separators=(",", ":"))


def _current_battlefield_grant_scopes(host, data):
    fragments = canonical_ability_fragments(data.get("ability_fragments", ()))
    return tuple(scope if instance is None else (scope, stamp, instance)
                 for scope, handler in (
                     ("own", BATTLEFIELD_CREATURE_ACTIVATION_GRANT_HANDLER),
                     ("opponent", OPPONENT_CREATURE_ACTIVATION_GRANT_HANDLER),
                 )
                 for stamp, instance in _grant_instances(host, fragments, handler))


def graveyard_creature_activated_abilities(host, recipient, fragments):
    """Materialize the live graveyard grants to this recipient, preserving prior instance keys."""
    from ..linked_exile_activations import GrantOrigin
    from .query import bind_card_donor_activations

    if recipient.zone != "battlefield" or recipient.phased_out:
        return ()
    abilities = []
    for handler, card_type in (
        (GRAVEYARD_CREATURE_ACTIVATION_GRANT_HANDLER, "creature"),
        (CONTROLLER_GRAVEYARD_ARTIFACT_GRANT_HANDLER, "artifact"),
    ):
        grants = tuple(_grant_instances(host, fragments, handler))
        if not grants:
            continue
        origin = GrantOrigin.from_card(recipient)
        for seat in host.active_seats:
            if card_type == "artifact" and seat != recipient.controller:
                continue
            for object_id in host.state.players[seat].zones["graveyard"]:
                donor = host.state.cards[object_id]
                if (donor.zone != "graveyard" or donor.object_kind != "card" or donor.face_down
                        or donor.is_token or donor.owner != seat):
                    continue
                for _, instance in grants:
                    abilities.extend(bind_card_donor_activations(
                        host, donor, card_type=card_type,
                        binding_identity=_grant_binding(origin, GrantOrigin.from_card(donor), instance),
                        ability_prefix=f"graveyard-{card_type}", first_line_index=37_500 + len(abilities),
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
    instance: tuple | None = None


def _evaluate_battlefield_activation_grants(host):
    from ..linked_exile_activations import GrantOrigin
    from .query import bind_donor_activation_catalog, current_activation_catalog, represented_donor_activation_catalog

    cards, names, concrete, grants = {}, {}, {}, []
    origins = {}
    for controller in host.active_seats:
        for object_id in host.state.players[controller].zones["battlefield"]:
            card = host.state.cards[object_id]
            if card.zone != "battlefield" or card.controller != controller or card.phased_out:
                continue
            data = host._effective_card_data(card, maximum_layer=Layer.ABILITY)
            cards[object_id] = card
            origins[object_id] = GrantOrigin.from_card(card)
            names[object_id] = public_object_rules_names(card, data)
            types, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
            if "creature" in types:
                catalog = current_activation_catalog(host, card, data)
                concrete[object_id] = tuple(represented_donor_activation_catalog(
                    host, card, catalog, types=types, subtypes=subtypes,
                ))
            for entry in _current_battlefield_grant_scopes(host, data):
                scope, stamp, instance = (entry, None, None) if isinstance(entry, str) else entry
                timestamp = max(card.zone_timestamp, origins[object_id].timestamp, stamp or 0)
                identity = object_id if scope == "own" else f"opponent:{object_id}"
                if instance is not None:
                    identity = dumps(("grant", identity, instance), separators=(",", ":"))
                grants.append((object_id, timestamp, scope, identity, instance))

    effects = tuple(
        BattlefieldActivationGrant(
            identity, timestamp,
            tuple(donor for donor in concrete if donor != receiver and (
                (cards[donor].controller == cards[receiver].controller and not same_rules_name(names[receiver], names[donor]))
                if scope == "own" else cards[donor].controller != cards[receiver].controller
            )),
            receiver, scope, instance=instance,
        )
        for receiver, timestamp, scope, identity, instance in grants
    )
    added = {}

    def dependencies_for(remaining):
        producing = {effect_id: effect.recipient_id for effect_id, effect in remaining.items()
                     if any(concrete[donor] for donor in effect.donor_ids)}
        return {effect_id: {key for key, recipient in producing.items() if recipient in effect.donor_ids}
                for effect_id, effect in remaining.items()}

    for effect in live_dependency_effect_order(effects, dependencies_for, []):
        origin = origins[effect.recipient_id]
        prefix = "battlefield-creature" if effect.scope == "own" else OPPONENT_CREATURE_ACTIVATION_PREFIX
        first_line_index = 35_000 if effect.scope == "own" else 38_000
        abilities = []
        for donor in effect.donor_ids:
            abilities.extend(bind_donor_activation_catalog(
                cards[donor], concrete[donor], binding_identity=_grant_binding(origin, origins[donor], effect.instance),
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
