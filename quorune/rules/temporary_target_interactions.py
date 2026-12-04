from __future__ import annotations

"""Typed predicates and choices for temporary target interactions."""

from dataclasses import dataclass
from typing import Any, Mapping

from ..object_predicate import ObjectQueryError, ObjectQuerySpec
from ..object_query import ObjectQueryResult, object_matches_query


TEMPORARY_TARGET_INTERACTION_CAPABILITY = (
    "continuous.resolution.temporary_target_interactions"
)


CHOSEN_COLOR_TARGET_GRANT_CAPABILITY = "continuous.resolution.chosen_color_target_grants"
CHOSEN_COLOR_TARGET_GRANT_MECHANIC = "chosen-color-temporary-target-grants"
CHOSEN_COLOR_TARGET_GRANT_FIELD = "chosen_color_target_grants_version"


def chosen_color_target_grant_effect(*, player="$controller", card="$target.0"):
    from ..ability_fragments import ToxicSpec, ability_fragment_to_dict
    from ..fixed_blocker_restrictions import FixedBlockerRestrictionSpec
    from ..qualified_hexproof import HEXPROOF_COLORS

    choices = [{"id": color, "label": name.title()} for name, color in HEXPROOF_COLORS.items()]
    branches = {
        color: [
            {
                "op": "apply_source_characteristics_until_end_of_turn", "schema_version": 7, "card": card,
                "keywords": [f"Hexproof From {name.title()}"],
                "ability_fragments": [ability_fragment_to_dict(ToxicSpec(value=1))],
                "exclude_source": False, "printed_only": False,
            },
            {
                "op": "grant_declaration_restriction_until_end_of_turn", "card": card,
                "restriction": FixedBlockerRestrictionSpec("color", color, schema_version=3).to_dict(),
            },
        ]
        for name, color in HEXPROOF_COLORS.items()
    }
    return {
        "op": "choose_option", CHOSEN_COLOR_TARGET_GRANT_FIELD: 1,
        "player": player, "prompt": "Choose a color.", "options": choices, "then_by_choice": branches,
    }


CHOSEN_CARD_TYPE_PROTECTION_CAPABILITY = "continuous.resolution.chosen_card_type_target_protection"
CHOSEN_CARD_TYPE_PROTECTION_FIELD = "chosen_card_type_target_protection_version"


def chosen_card_type_target_protection_effect(*, player="$controller", card="$target.0"):
    from ..ability_fragments import ProtectionQualityKind, ProtectionSpec, ability_fragment_to_dict
    from ..type_subtype_vocabulary import CARD_TYPES

    return {
        "op": "choose_option", CHOSEN_CARD_TYPE_PROTECTION_FIELD: 1, "player": player,
        "prompt": "Choose a card type for protection.",
        "options": [{"id": card_type, "label": card_type.title()} for card_type in CARD_TYPES],
        "then_by_choice": {
            card_type: [{
                "op": "grant_keyword_until_end_of_turn", "card": card, "keyword": "Protection",
                "ability_fragment": ability_fragment_to_dict(ProtectionSpec(ProtectionQualityKind.CARD_TYPE, card_type)),
            }]
            for card_type in CARD_TYPES
        },
    }


def chosen_card_type_protection_target_result(value, *, stack, actor, controller, choices, selected, query):
    from ..replacement.immutable import FrozenMap
    from ..type_subtype_vocabulary import CARD_TYPES

    if (stack is None or stack.controller != actor or actor != controller or actor not in query.active_seats
            or stack.kind not in {"activated_ability", "activated_ability_copy"}
            or len(stack.targets) != 1 or type(stack.targets[0]) is not str):
        raise ValueError("The card type choice lost its original resolving activation or target")
    target, = stack.targets
    expected = chosen_card_type_target_protection_effect(player=actor, card=target)
    if (type(value.get(CHOSEN_CARD_TYPE_PROTECTION_FIELD)) is not int or choices != set(CARD_TYPES)
            or selected not in CARD_TYPES or FrozenMap(value) != FrozenMap(expected)):
        raise ValueError("Choose one canonical card type for the original creature")
    snapshot = stack.target_snapshots.get(target)
    if (not isinstance(snapshot, Mapping) or type(snapshot.get("object_id")) is not str
            or not snapshot["object_id"] or type(snapshot.get("zone_change_counter")) is not int
            or snapshot["zone_change_counter"] < 0):
        raise ValueError("The card type choice requires its original target incarnation")
    row = query.object(target, zones=("battlefield",))
    identity = f"{snapshot['object_id']}@{snapshot['zone_change_counter']}"
    if (row is None or row.phased_out or row.logical_object_id != identity
            or row.controller != actor or "creature" not in row.types):
        return ()
    return tuple(expected["then_by_choice"][selected])


LAND_COUNT_SIGN_FIELD = "chosen_land_count_modifier_version"
LAND_COUNT_SIGN_MECHANIC = "chosen-land-count-target-modifier"
LAND_COUNT_SIGN_CAPABILITY = "continuous.resolution.chosen_land_count_target_modifier"
LAND_COUNT_SIGN_OPTIONS = ("increase", "decrease")


def land_count_sign_effect(subtype, *, player="$controller", card="$target.0"):
    from ..basic_land_types import BASIC_LAND_MANA

    if type(subtype) is not str or subtype not in BASIC_LAND_MANA:
        raise ValueError("The modifier needs a canonical basic land subtype")
    return {
        "op": "choose_option", LAND_COUNT_SIGN_FIELD: 1, "player": player, "card": card,
        "land_subtype": subtype, "prompt": "Choose whether to increase or decrease the creature's power and toughness.",
        "options": [{"id": "increase", "label": "+X/+X"}, {"id": "decrease", "label": "-X/-X"}],
    }


def land_count_sign_payload_dependencies(value):
    from ..replacement.immutable import FrozenMap

    if LAND_COUNT_SIGN_FIELD not in value:
        return ()
    if (type(value[LAND_COUNT_SIGN_FIELD]) is not int
            or FrozenMap(value) != FrozenMap(land_count_sign_effect(value.get("land_subtype")))):
        raise ValueError("The land-count sign choice requires its exact target, actor and choices")
    return (
        LAND_COUNT_SIGN_CAPABILITY, TEMPORARY_TARGET_INTERACTION_CAPABILITY, "target.revalidate_resolution",
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
    )


def land_count_signed_target_result(value, *, stack, actor, controller, choices, selected, query):
    """Use only the original target and the resolving controller's current lands."""
    from ..object_query import query_objects
    from ..replacement.immutable import FrozenMap

    if (stack is None or stack.controller != actor or actor != controller or actor not in query.active_seats
            or stack.kind not in {"activated_ability", "activated_ability_copy"}
            or len(stack.targets) != 1 or type(stack.targets[0]) is not str):
        raise ValueError("The sign choice lost its original resolving activation or target")
    target, = stack.targets
    subtype = value.get("land_subtype")
    if (type(value.get(LAND_COUNT_SIGN_FIELD)) is not int or choices != set(LAND_COUNT_SIGN_OPTIONS)
            or selected not in LAND_COUNT_SIGN_OPTIONS
            or FrozenMap(value) != FrozenMap(land_count_sign_effect(subtype, player=actor, card=target))):
        raise ValueError("The sign choice changed its bound target or quantity")
    snapshot = stack.target_snapshots.get(target)
    if (not isinstance(snapshot, Mapping) or type(snapshot.get("object_id")) is not str
            or type(snapshot.get("zone_change_counter")) is not int):
        raise ValueError("The sign choice requires the announced target incarnation")
    row = query.object(target, zones=("battlefield",))
    identity = f"{snapshot['object_id']}@{snapshot['zone_change_counter']}"
    if (row is None or row.phased_out or row.logical_object_id != identity
            or "creature" not in row.types):
        return ()
    predicate = ObjectQuerySpec(zones=("battlefield",), controller=actor,
                                types_all=("land",), subtypes_all=(subtype,))
    count = len(query_objects(query.objects(zones=("battlefield",), controller=actor), predicate))
    if not count:
        return ()
    delta = count if selected == "increase" else -count
    return ({"op": "modify_stats_until_end_of_turn", "card": target, "power": delta, "toughness": delta},)


class TemporaryTargetInteractionError(ValueError):
    """A temporary target interaction descriptor is malformed."""


@dataclass(frozen=True, slots=True)
class TargetConditionSpec:
    """One closed disjunction over a target's current public state."""

    queries_any: tuple[ObjectQuerySpec, ...] = ()
    has_any_counter: bool = False

    def __post_init__(self) -> None:
        queries = tuple(self.queries_any)
        if (
            type(self.has_any_counter) is not bool
            or not (queries or self.has_any_counter)
            or len(queries) > 2
            or any(not isinstance(value, ObjectQuerySpec) for value in queries)
        ):
            raise TemporaryTargetInteractionError(
                "Target condition is outside the closed grammar"
            )
        for query in queries:
            if (
                query.zones != ("battlefield",)
                or query.owner is not None
                or query.controller is not None
                or query.excluded_controllers
                or query.include_phased_out
                or query.known_to_actor is not None
                or query.exclude_ref is not None
            ):
                raise TemporaryTargetInteractionError(
                    "Target condition query is outside the current public boundary"
                )
        object.__setattr__(self, "queries_any", queries)

    def to_dict(self) -> dict[str, Any]:
        return {
            "queries_any": [query.to_dict() for query in self.queries_any],
            "has_any_counter": self.has_any_counter,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "TargetConditionSpec":
        if not isinstance(value, Mapping) or set(value) != {
            "queries_any",
            "has_any_counter",
        }:
            raise TemporaryTargetInteractionError(
                "Target condition fields are incomplete or unknown"
            )
        raw_queries = value["queries_any"]
        if not isinstance(raw_queries, (list, tuple)):
            raise TemporaryTargetInteractionError(
                "Target condition queries must be an array"
            )
        try:
            queries = tuple(
                ObjectQuerySpec.from_dict(query) for query in raw_queries
            )
        except (ObjectQueryError, TypeError, ValueError) as exc:
            raise TemporaryTargetInteractionError(str(exc)) from exc
        return cls(
            queries_any=queries,
            has_any_counter=value["has_any_counter"],
        )

    def matches(self, row: ObjectQueryResult) -> bool:
        if not isinstance(row, ObjectQueryResult):
            raise TemporaryTargetInteractionError(
                "Target condition requires current typed characteristics"
            )
        return bool(
            (self.has_any_counter and any(int(value) > 0 for value in row.counters.values()))
            or any(object_matches_query(row, query) for query in self.queries_any)
        )

    @property
    def guarantees_creature(self) -> bool:
        """Every matching alternative must explicitly require a creature."""
        return bool(
            not self.has_any_counter and self.queries_any
            and all("creature" in query.types_all or query.types_any == ("creature",)
                    for query in self.queries_any)
        )


__all__ = [
    "TEMPORARY_TARGET_INTERACTION_CAPABILITY",
    "TargetConditionSpec",
    "TemporaryTargetInteractionError",
]
