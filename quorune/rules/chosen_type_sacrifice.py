"""Activation prices tied to the creature type chosen for the source."""

from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import thaw_value

CHOSEN_TYPE_PRICE = 80
CHOSEN_TYPE_CAPABILITY = "activation.etchings.sacrifice_chosen_type_grant_indestructible"


def creature_predicate():
    return ObjectQuerySpec(zones=("battlefield",), controller="$actor",
                           types_any=("creature",), known_to_actor=True)


def validate_choice(choice):
    if (choice.kind != "sacrifice_one" or choice.count != 1 or choice.zone != "battlefield"
            or choice.another or choice.predicate_union is not None
            or ObjectQuerySpec.from_dict(thaw_value(choice.predicate)) != creature_predicate()):
        raise ValueError("The chosen type price requires one controlled creature")


def payload_dependencies(value):
    if value.get("sacrifice_schema_version") != CHOSEN_TYPE_PRICE:
        return ()
    from ..activation_cost_choice import CostChoice

    if "k" in value:
        if set(value) != {"k", "n", "z", "q", "sacrifice_schema_version"}:
            raise ValueError("Malformed chosen type price")
        CostChoice(kind=value["k"], count=value["n"], zone=value["z"], predicate=value["q"],
                   sacrifice_schema_version=value["sacrifice_schema_version"])
    else:
        CostChoice.from_dict(value)
    return ("activation.selected_zone_change.fixed", CHOSEN_TYPE_CAPABILITY)


def chosen_candidates(host, actor, source, candidates):
    from ..semantic_runtime.combat_triggers_04_runtime import (
        etchings_chosen_creature_type, etchings_eligible_sacrifice_cards,
    )

    subtype = etchings_chosen_creature_type(source)
    eligible = {c.ref for c in etchings_eligible_sacrifice_cards(host, actor, subtype)}
    return tuple(ref for ref in candidates if ref in eligible)
