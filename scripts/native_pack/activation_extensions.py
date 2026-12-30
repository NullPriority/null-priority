"""Typed stock activation prerequisites and additional object obligations."""

from quorune.chosen_color_mana_abilities import ChosenColorActivatedManaAbilitySpec
from quorune.chosen_color_mana_model import CHOSEN_COLOR_MANA_HANDLER_ID
from quorune.object_predicate import ObjectQuerySpec

from .context import PackError
from .predicates import lower_object_predicate


SELF_ZONE_MOVE = "ability.activated.self-zone-move.v1"


def own_graveyard_return(ability, descriptor, catalog):
    """Prove the exact paid nonmana return shell; Effects owns the actual move."""
    stock_shadow = {**catalog, "builtin_semantic_key": None}
    expected = {
        "event": "activate", "handler_id": SELF_ZONE_MOVE,
        "requires_complete_card_program": True, "schema_version": 1,
        "move": {
            "ability": stock_shadow, "origin": "graveyard", "destination": "battlefield",
            "requires_complete_card_program": True, "schema_version": 1,
            "source_form": "card", "tapped": True,
        },
    }
    if (descriptor != expected or type(descriptor["schema_version"]) is not int
            or type(descriptor["move"]["schema_version"]) is not int
            or ability.event != "activate" or ability.active_zone != "graveyard"
            or ability.provenance.get("template_id") != "activated-self-zone-move-v1"
            or catalog["zones"] != ["graveyard"] or catalog["mana_ability"] or catalog["sorcery_speed"]
            or catalog["tap_source"] or catalog["sacrifice_source"] or catalog["discard_source"]
            or not any(catalog["mana"].values())
            or ability.target_schema is not None or catalog["target_schema"] is not None
            or len(ability.effects) != 1 or ability.effects[0].get("op") != "self_zone_move"):
        raise PackError("Other-zone activation requires the exact owned graveyard return carrier")
    return "own_graveyard"


def source_chosen_color(ability, descriptor, catalog):
    expected = {"event": "activate", "handler_id": CHOSEN_COLOR_MANA_HANDLER_ID,
                "schema_version": 1}
    if (not isinstance(descriptor, dict) or set(descriptor) != {*expected, "ability"}
            or any(descriptor[key] != value for key, value in expected.items())
            or type(descriptor["schema_version"]) is not int
            or "mana.production.source_chosen_color" not in ability.capability_dependencies):
        raise PackError("Chosen-color output has an unsupported stock authority")
    try:
        proof = ChosenColorActivatedManaAbilitySpec.from_dict(descriptor["ability"])
    except ValueError as error:
        raise PackError(str(error)) from error
    costs = proof.costs.to_dict()
    output = proof.output.to_dict()
    if (proof.to_dict() != descriptor["ability"]
            or output != {"kind": "source_chosen_color_mana", "schema_version": 1,
                          "amount": 1, "fixed_alternative": None, "restriction": None}
            or output != catalog["dynamic_mana_output"] or catalog["fixed_mana_outputs"] != []
            or catalog["color_set_mana_output"] is not None or catalog["mana_spend_restriction"] is not None
            or catalog["cost_text"] != "{T}" or not catalog["tap_source"]
            or any(catalog["mana"].values()) or catalog["sacrifice_source"] or catalog["life_payment"] != 0
            or costs["mana_cost"] != catalog["mana"]
            or any(costs[key] != catalog[key] for key in ("ability_id", "line_index", "cost_text",
                                                          "effect_text", "oracle_line", "tap_source",
                                                          "sacrifice_source", "life_payment"))):
        raise PackError("Chosen-color output falls outside the bound single-unit ordinary tap")
    # The stock decoder verifies its internal dummy mode. Actual mana must
    # come from the exact current source entry color, never from that mode.
    return {"kind": "mana", "value": {"kind": "chosen_color"}}


def source_counter(ability, catalog_receipt):
    if catalog_receipt is None:
        return None
    if (catalog_receipt != {"schema_version": 1, "amount": 1, "counter_name": "page"}
            or type(catalog_receipt["schema_version"]) is not int
            or type(catalog_receipt["amount"]) is not int
            or not isinstance(ability.cost_schema, dict)
            or ability.cost_schema.get("source_counter_removal_cost") != catalog_receipt
            or "activation.source_counter_removal.fixed" not in ability.capability_dependencies):
        raise PackError("Source counter price lacks the exact authored page removal")
    return {"counter": "page", "amount": 1}


def selected_goblin_payment(ability, catalog_choices, *, schema_version):
    if not catalog_choices:
        return None
    exact = ObjectQuerySpec(zones=("battlefield",), controller="$actor", known_to_actor=True,
                            subtypes_all=("goblin",))
    query = exact.to_dict()
    catalog = {"another": False, "card_type": None, "count": 1, "kind": "sacrifice_one",
               "predicate": query, "zone": "battlefield"}
    semantic = {"k": "sacrifice_one", "n": 1, "q": query, "z": "battlefield"}
    if (catalog_choices != [catalog] or type(catalog_choices[0]["count"]) is not int
            or not isinstance(ability.cost_schema, dict) or ability.cost_schema.get("choices") != [semantic]
            or type(ability.cost_schema["choices"][0]["n"]) is not int
            or "activation.selected_zone_change.fixed" not in ability.capability_dependencies):
        raise PackError("Selected sacrifice lacks the exact matching one-Goblin price")
    native_query = ObjectQuerySpec(zones=("battlefield",), subtypes_any=("goblin",))
    predicate = lower_object_predicate(
        native_query.to_dict(), controller="context_controller", schema_version=schema_version,
    )
    return {"objects": [{"kind": "sacrifice", "predicate": predicate}]}
