"""Closed authority and collected choices for a targeted private search round."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..errors import GameRuleError
from ..library_search_model import FixedCountedLibrarySearchTemplate
from ..replacement.immutable import FrozenMap, thaw_value
from .library_selection import LibrarySelectionObjectIdentity


CAPABILITY = "library.search.target_pair_private_top"
MECHANIC = "target-pair-private-library-search"
ROUND_FIELD = "targeted_search_round"
TARGET_PLAYER_CAPABILITY = "library.search.target_player_private_top"
TARGET_PLAYER_MECHANIC = "target-player-private-library-top-search"
TARGET_PLAYER_TEMPLATE = "boast-target-player-private-library-top-search-v1"


def target_pair_search_effect():
    return {"op": "search", ROUND_FIELD: 1, "targeted_players": "$targets"}


def target_pair_search_schema():
    return {"zones": ["player"], "categories": ["player"], "player_relation": "any", "count": 2}


def target_player_search_effect():
    return {"op": "search", ROUND_FIELD: 2, "targeted_players": "$targets"}


def target_player_search_schema():
    return {**target_pair_search_schema(), "count": 1}


def one_private_library_search():
    return FixedCountedLibrarySearchTemplate(1, False, FrozenMap({}), "library_top", False).effect()


def target_pair_search_payload_dependencies(effect):
    if effect.get("op") != "search" or ROUND_FIELD not in effect:
        return ()
    if type(effect[ROUND_FIELD]) is not int or thaw_value(effect) != target_pair_search_effect():
        raise ValueError("Targeted library search requires its complete printed instruction")
    return (CAPABILITY, "target.revalidate_resolution")


def target_pair_search_node_capabilities(*, effects, target_schema, mechanic_ids):
    if MECHANIC not in mechanic_ids or len(effects) != 1 or thaw_value(target_schema) != target_pair_search_schema():
        return ()
    try:
        return target_pair_search_payload_dependencies(effects[0])
    except (TypeError, ValueError):
        return ()


def targeted_search_round_payload_dependencies(effect):
    if not isinstance(effect, Mapping) or effect.get("op") != "search" or ROUND_FIELD not in effect:
        return ()
    if type(effect[ROUND_FIELD]) is int and effect[ROUND_FIELD] == 2:
        if thaw_value(effect) != target_player_search_effect():
            raise ValueError("Target-player library search requires its original private top instruction")
        return (TARGET_PLAYER_CAPABILITY, "target.revalidate_resolution")
    return target_pair_search_payload_dependencies(effect)


def target_player_search_node_capabilities(*, effects, target_schema, mechanic_ids):
    if (TARGET_PLAYER_MECHANIC not in mechanic_ids or len(effects) != 1
            or not isinstance(target_schema, Mapping) or type(target_schema.get("count")) is not int
            or thaw_value(target_schema) != target_player_search_schema()
            or not isinstance(effects[0], Mapping) or effects[0].get(ROUND_FIELD) != 2):
        return ()
    try:
        return targeted_search_round_payload_dependencies(effects[0])
    except (TypeError, ValueError):
        return ()


def target_player_search_activation_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    from ..activation_usage import ActivationLimit

    if (active_zone != "battlefield" or not isinstance(cost_schema, Mapping) or cost_schema.get("boast") is not True
            or cost_schema.get("activation_limit") != ActivationLimit.ONCE_PER_TURN.value
            or cost_schema.get("uncompiled_costs")):
        return ()
    return target_player_search_node_capabilities(effects=effects, target_schema=target_schema, mechanic_ids=mechanics)


def target_player_search_runtime_dependencies(program):
    from ..activation_condition_model import ActivationConditionKind
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import activated_abilities_from_descriptors

    if (TARGET_PLAYER_CAPABILITY not in program.capability_dependencies
            and TARGET_PLAYER_MECHANIC not in program.coverage
            and not any(isinstance(effect, Mapping) and effect.get(ROUND_FIELD) == 2 for effect in program.effects)):
        return ()
    required = target_player_search_activation_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    abilities = activated_abilities_from_descriptors(program.handlers)
    if (not required or program.event != "activate" or program.event_condition is not None
            or program.trigger_limit is not None or program.provenance.get("template_id") != TARGET_PLAYER_TEMPLATE
            or len(program.handlers) != 1 or len(abilities) != 1):
        raise ValueError("A targeted private top search needs its original complete Boast")
    ability, = abilities
    if (not ability.boast or not ability.compiled_cost or ability.sorcery_speed
            or ability.builtin_semantic_key != program.key
            or tuple(condition.kind for condition in ability.activation_conditions) != (ActivationConditionKind.SOURCE_ATTACKED_THIS_TURN,)
            or FrozenMap(program.target_schema) != ability.target_schema
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("Target-player library search changed its original activation or target")
    return required


@dataclass(frozen=True, slots=True)
class PrivateFind:
    seat: str
    choice_id: str | None
    card: LibrarySelectionObjectIdentity | None
    destination_controller: str | None = None

    def __post_init__(self):
        if (type(self.seat) is not str or not self.seat
                or (self.choice_id is not None and (type(self.choice_id) is not str or not self.choice_id))
                or (self.card is not None and (not isinstance(self.card, LibrarySelectionObjectIdentity) or self.choice_id is None))
                or (self.destination_controller is not None and (type(self.destination_controller) is not str
                     or self.destination_controller in ("", self.seat) or self.card is None))):
            raise GameRuleError("The private library find lost its original current choice")

    def to_dict(self):
        return {"seat": self.seat, "choice_id": self.choice_id, "card": self.card.to_dict() if self.card else None,
                "destination_controller": self.destination_controller}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {"seat", "choice_id", "card", "destination_controller"}:
            raise GameRuleError("The private library find has unexpected fields")
        card = LibrarySelectionObjectIdentity.from_dict(value["card"]) if value["card"] is not None else None
        return cls(value["seat"], value["choice_id"], card, value["destination_controller"])


@dataclass(frozen=True, slots=True)
class TargetedSearchRound:
    seats: tuple[str, ...]
    findings: tuple[PrivateFind, ...] = ()

    def __post_init__(self):
        if (not 1 <= len(self.seats) <= 2 or any(type(seat) is not str or not seat for seat in self.seats)
                or len(set(self.seats)) != len(self.seats)
                or tuple(found.seat for found in self.findings) != self.seats[:len(self.findings)]
                or len(self.findings) > len(self.seats)):
            raise GameRuleError("The targeted search round lost its APNAP participants")

    @property
    def next_seat(self):
        return self.seats[len(self.findings)] if len(self.findings) < len(self.seats) else None

    def to_dict(self):
        return {"schema_version": 1, "seats": list(self.seats), "findings": [value.to_dict() for value in self.findings]}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "seats", "findings"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1
                or not isinstance(value["seats"], (list, tuple)) or not isinstance(value["findings"], (list, tuple))):
            raise GameRuleError("The targeted search round has unexpected fields")
        return cls(tuple(value["seats"]), tuple(PrivateFind.from_dict(row) for row in value["findings"]))
