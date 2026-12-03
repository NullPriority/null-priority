"""Own one qualified search and a fixed result from its subsequent random discard."""
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from ..library_search_model import FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID, FixedCountedLibrarySearchTemplate
from ..random_discard import RANDOM_DISCARD_MECHANIC, RANDOM_DISCARD_OPERATION, RandomDiscardIntent, random_discard_node_capabilities
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_trigger_events import ZoneTransitionKind, sealed_public_characteristic_facts
from .committed_quantity_followups import CommittedQuantityFollowup
from .effect_shape_walkers import nested_effects


CAPABILITY = "resolution.effect.search_shuffle_random_discard_damage"
MECHANIC = "qualified-search-shuffle-random-discard-damage"
TEMPLATE = "qualified-search-shuffle-random-discard-damage-v1"
FIELD = "committed_random_discard_damage"
CARD_TYPES = ("artifact", "creature")


@dataclass(frozen=True, slots=True)
class SearchShuffleDiscardDamage:
    card_type: str
    damage: int

    def __post_init__(self):
        if self.card_type not in CARD_TYPES or type(self.damage) is not int or not 1 <= self.damage <= 5:
            raise ValueError("Search and random discard require one supported card type and fixed damage")

    def to_dict(self):
        return {"schema_version": 1, "card_type": self.card_type, "damage": self.damage}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "card_type", "damage"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("Random discard damage requires its exact versioned scope")
        return cls(value["card_type"], value["damage"])

    def damage_effect(self):
        return {"op": "damage_each_opponent", "source": "$source", "amount": self.damage}

    def effects(self):
        search = FixedCountedLibrarySearchTemplate(1, False, FrozenMap({"types": [self.card_type]}), "hand", True)
        return (search.effect(), {"op": RANDOM_DISCARD_OPERATION, "actor": "$controller", "players": ["$controller"],
                                  "count": 1, FIELD: self.to_dict()})


def search_shuffle_discard_node_capabilities(*, effects, target_schema, mechanic_ids):
    if MECHANIC not in mechanic_ids or target_schema is not None or len(effects) != 2:
        return ()
    from .damage_capability_shapes import fixed_damage_node_capabilities
    from .library_search_capability_shapes import fixed_counted_library_search_node_capabilities

    try:
        spec = SearchShuffleDiscardDamage.from_dict(effects[1].get(FIELD))
        value = tuple(thaw_value(effects))
        if value != spec.effects() or type(value[1]["count"]) is not int:
            return ()
        FixedCountedLibrarySearchTemplate.from_effect(value[0])
    except (TypeError, ValueError):
        return ()
    search = fixed_counted_library_search_node_capabilities(effects=(value[0],), target_schema=None,
        mechanic_ids=(FIXED_COUNTED_LIBRARY_SEARCH_MECHANIC_ID,))
    random = random_discard_node_capabilities(effects=({key: child for key, child in value[1].items() if key != FIELD},),
        target_schema=None, mechanic_ids=(RANDOM_DISCARD_MECHANIC,))
    damage = fixed_damage_node_capabilities(effects=(spec.damage_effect(),), target_schema=None, mechanic_ids=("cr-120-damage",))
    if search and random and damage:
        return tuple(sorted({CAPABILITY, "zone.change.destination_replacement", *search, *random, *damage}))
    return ()


def search_shuffle_discard_runtime_dependencies(program):
    if (MECHANIC not in program.coverage and CAPABILITY not in program.capability_dependencies
            and not any(FIELD in effect for effect in nested_effects((program.effects, program.handlers)))):
        return ()
    dependencies = search_shuffle_discard_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanic_ids=program.coverage,
    )
    if (not dependencies or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:") or program.handlers or program.cost_schema is not None
            or program.event_condition is not None or program.requires_arbiter):
        raise ValueError("Random discard damage requires its original ordered untargeted search spell")
    return dependencies


@dataclass(frozen=True, slots=True)
class SearchRandomDiscardIntent(RandomDiscardIntent):
    damage_scope: SearchShuffleDiscardDamage | None = None
    instruction_pointer: int | None = None

    def __post_init__(self):
        RandomDiscardIntent.__post_init__(self)
        origin = self.effect_origin
        if (not isinstance(self.damage_scope, SearchShuffleDiscardDamage) or self.count != 1
                or self.players != (self.actor,) or origin is None or origin.kind not in {"spell", "spell_copy"}
                or type(self.instruction_pointer) is not int or self.instruction_pointer <= 0
                or self.randomization_key != f"{origin.stack_ref}|{self.instruction_pointer}"):
            raise ValueError("Random discard damage requires one resolving controller and its sealed instruction")


def require_resolving_discard_program(host, intent):
    item = next((item for item in host.state.stack if item.ref == intent.effect_origin.stack_ref), None)
    program = host.semantics.get(item.semantic_key) if item is not None and item.semantic_key else None
    if (item is None or item.kind != intent.effect_origin.kind or item.controller != intent.actor
            or item.context.get("currently_resolving") is not True or item.targets or item.modes
            or program is None or not host.semantic_program_is_current_trusted(program)
            or not search_shuffle_discard_runtime_dependencies(program)
            or SearchShuffleDiscardDamage.from_dict(program.effects[1][FIELD]) != intent.damage_scope):
        raise ValueError("Random discard damage cannot substitute another stack instruction")


@dataclass(slots=True)
class _DiscardObservation:
    intent: SearchRandomDiscardIntent
    hand_identity: str
    seen: bool = False
    matching: bool = False


_DISCARD_OBSERVATION: ContextVar[_DiscardObservation | None] = ContextVar("search_discard_match", default=None)


@contextmanager
def observe_search_discard(intent, hand_identity):
    observation = _DiscardObservation(intent, hand_identity)
    token = _DISCARD_OBSERVATION.set(observation)
    try:
        yield observation
    finally:
        _DISCARD_OBSERVATION.reset(token)


def is_private_search_discard_replacement(prepared, card, *, discard_effect_origin, discard_was_revealed):
    observation = _DISCARD_OBSERVATION.get()
    if (observation is None or discard_effect_origin != observation.intent.effect_origin
            or prepared.transition_kind is not ZoneTransitionKind.DISCARD or prepared.origin != "hand"
            or prepared.logical_object_id != observation.hand_identity or discard_was_revealed is not False):
        return False
    from ..zone_transition_model import HIDDEN_ZONES, PUBLIC_ZONES

    hidden = card.zone in HIDDEN_ZONES or card.zone in PUBLIC_ZONES and card.face_down
    return (card.owner == observation.intent.actor and prepared.object_id == card.object_id
            and prepared.destination == card.zone and card.zone != "hand" and hidden
            and prepared.logical_object_id == f"{card.object_id}@{card.zone_change_counter - 1}")


def capture_search_discard_result(occurrence, card):
    observation = _DISCARD_OBSERVATION.get()
    if observation is None:
        return
    intent = observation.intent
    if (occurrence.transition_kind is not ZoneTransitionKind.DISCARD or occurrence.origin != "hand"
            or occurrence.destination == "hand" or occurrence.previous_controller != intent.actor
            or occurrence.previous_logical_object_id != observation.hand_identity
            or occurrence.current_logical_object_id == observation.hand_identity
            or occurrence.discard_effect_origin != intent.effect_origin):
        return
    if ((card.object_id, card.ref, card.logical_object_id, card.zone)
            != (occurrence.object_id, occurrence.card_ref, occurrence.current_logical_object_id, occurrence.destination)):
        raise ValueError("The committed random discard lost its original moved card")
    if observation.seen:
        raise ValueError("The original random discard committed more than one matching occurrence")
    observation.seen = True
    from ..zone_transition_model import PUBLIC_ZONES

    publicly_known = occurrence.discard_was_revealed or (occurrence.destination in PUBLIC_ZONES and not card.face_down)
    if publicly_known and occurrence.card_object:
        types = sealed_public_characteristic_facts(occurrence.previous_characteristics)["types"]
        observation.matching = intent.damage_scope.card_type in types


def random_discard_damage_followup(observation):
    return CommittedQuantityFollowup((FrozenMap(observation.intent.damage_scope.damage_effect()),) if observation.matching else ())
