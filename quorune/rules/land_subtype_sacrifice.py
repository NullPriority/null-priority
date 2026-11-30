"""A simultaneous activation price paid by lands with two distinct subtypes."""

from dataclasses import replace

from ..additional_cost_vocabulary import SACRIFICE_ONE_COST
from ..landwalk_vocabulary import BASIC_LAND_TYPES
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value


LAND_SUBTYPE_PAIR_VERSION = 12
LAND_SUBTYPE_PAIR_CAPABILITY = "activation.selected_zone_change.land_subtype_pair"


def land_subtype_pair_predicate(first: str, second: str) -> ObjectQuerySpec:
    if first == second or first not in BASIC_LAND_TYPES or second not in BASIC_LAND_TYPES:
        raise ValueError("A land sacrifice pair requires two different basic land subtypes")
    return ObjectQuerySpec(
        zones=("battlefield",), controller="$actor", types_all=("land",),
        subtypes_any=(first, second), known_to_actor=True,
    )


def validate_land_subtype_pair_choice(choice) -> None:
    query = ObjectQuerySpec.from_dict(thaw_value(choice.predicate))
    if (
        choice.kind != SACRIFICE_ONE_COST or choice.zone != "battlefield" or choice.count != 2
        or choice.another or len(query.subtypes_any) != 2
        or query != land_subtype_pair_predicate(*query.subtypes_any)
    ):
        raise ValueError("A land sacrifice pair requires two controlled lands covering the printed subtypes")


def land_subtype_pair_payload_dependencies(value):
    if type(value.get("sacrifice_schema_version")) is not int or value["sacrifice_schema_version"] != LAND_SUBTYPE_PAIR_VERSION:
        return ()
    from ..activation_cost_choice import CostChoice

    if "k" in value:
        if set(value) != {"k", "n", "z", "q", "sacrifice_schema_version"}:
            raise ValueError("The compact land sacrifice pair price has a closed shape")
        CostChoice(kind=value["k"], count=value["n"], zone=value["z"], predicate=value["q"],
                   sacrifice_schema_version=LAND_SUBTYPE_PAIR_VERSION)
    else:
        CostChoice.from_dict(value)
    return ("activation.selected_zone_change.fixed", LAND_SUBTYPE_PAIR_CAPABILITY)


def land_subtype_pair_candidates(host, actor, cost):
    """Return the two current groups that can contribute to a complete payment."""
    from .casting_additional_costs import fixed_zone_change_cost_candidates

    groups = tuple(
        fixed_zone_change_cost_candidates(
            host, actor=actor, cost=replace(
                cost, count=1,
                predicate=replace(cost.predicate, subtypes_any=(), subtypes_all=(subtype,)),
            ),
        )
        for subtype in cost.predicate.subtypes_any
    )
    return groups if all(groups) and len(set().union(*groups)) >= 2 else ((), ())


def matches_land_subtype_pair(refs, groups) -> bool:
    if (not isinstance(refs, (list, tuple)) or len(refs) != 2
            or any(type(ref) is not str for ref in refs) or refs[0] == refs[1]):
        return False
    first, second = groups
    return (refs[0] in first and refs[1] in second) or (refs[1] in first and refs[0] in second)
