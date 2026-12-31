from __future__ import annotations

"""Closed fixed homogeneous zone-change costs for activated abilities."""

from dataclasses import replace
from . import regex_working_set as re

from ..abilities import ActivatedAbility, CostChoice
from ..additional_cost_vocabulary import (
    DISCARD_ONE_COST,
    EXILE_ONE_FROM_GRAVEYARD_COST,
    FIXED_ZONE_CHANGE_COST_CONTRACTS,
    RETURN_ONE_TO_OWNER_HAND_COST,
    SACRIFICE_ONE_COST,
)
from ..landwalk_vocabulary import BASIC_LAND_TYPES
from ..rules.chosen_type_sacrifice import CHOSEN_TYPE_PRICE, creature_predicate
from ..rules.land_subtype_sacrifice import LAND_SUBTYPE_PAIR_VERSION, land_subtype_pair_predicate
from ..rules.named_sacrifice_cost_model import (
    NAMED_SACRIFICE_COST_VERSION, NAMED_SACRIFICE_NAME_FIELD, named_creature_sacrifice_predicate,
)
from ..replacement.immutable import FrozenMap
from ..sacrifice_union_model import (
    ANOTHER_CREATURE_ALTERNATIVE_VERSION, another_creature_or,
    colored_or_artifact_creature_sacrifice, controlled_permanent_predicate,
)
from .spell_additional_cost_templates import (
    _COLOR_WORDS,
    fixed_sacrifice_additional_cost_template,
    fixed_zone_change_additional_cost_template,
)


_ANOTHER_SACRIFICE = re.compile(
    r"^sacrifice another (?P<quality>[A-Za-z][A-Za-z -]*)$",
    re.IGNORECASE,
)
_ANOTHER_GRAVEYARD_EXILE = re.compile(
    r"^exile another (?P<quality>[A-Za-z][A-Za-z -]*) from your graveyard$",
    re.IGNORECASE,
)
_COUNTED_OTHER_SACRIFICE = re.compile(
    r'^sacrifice (?P<count>two|three|four|five|six|seven|eight|nine|ten|[2-9]|10) other (?P<quality>[A-Za-z][A-Za-z -]*)$', re.I,
)
_NAMED_SIX_CREATURE_COST = re.compile(
    r"Sacrifice (?:(?P<single>a) creature|(?P<six>six|6) creatures) named (?P<name>[^$,:;.]+)", re.I,
)
_BASIC_LAND_SUBTYPE = "|".join(sorted(BASIC_LAND_TYPES))
_LAND_SUBTYPE_PAIR = re.compile(
    rf"Sacrifice an? (?P<first>{_BASIC_LAND_SUBTYPE}) and an? (?P<second>{_BASIC_LAND_SUBTYPE})", re.I,
)
_COLORED_OR_ARTIFACT_CREATURE_COST = re.compile(
    r"Sacrifice a (?P<color>white|blue|black|red|green) or artifact creature", re.I,
)


_ANOTHER_GRAVEYARD_EXILE = re.compile(
    r"^exile another (?P<quality>[A-Za-z][A-Za-z -]* card) from your graveyard$",
    re.IGNORECASE,
)
_COUNTED_OTHER_GRAVEYARD_EXILE = re.compile(
    r"^exile (?P<count>two|three|four|five|six|seven|eight|nine|ten|[2-9]|10) other "
    r"(?P<quality>cards|[A-Za-z][A-Za-z -]* cards?) from your graveyard$",
    re.IGNORECASE,
)
_COUNTED_OTHER_ARTIFACT_OR_CREATURE_SACRIFICE = re.compile(
    r"^sacrifice (?P<count>two|three|four|five|six|seven|eight|nine|ten|[2-9]|10) "
    r"other artifacts and/or creatures$",
    re.IGNORECASE,
)


def _activation_cost_clause(
    cost_text: str, *, ability: ActivatedAbility | None = None,
) -> tuple[str, bool]:
    """Normalize activation-only ownership and source-exclusion grammar."""

    clause = " ".join(cost_text.strip().removesuffix(".").split())
    if clause.casefold().startswith("sacrifice "):
        clause = re.sub(
            r"\s+you control$", "", clause, flags=re.IGNORECASE
        )
    counted_other = _COUNTED_OTHER_SACRIFICE.fullmatch(clause)
    if counted_other is not None:
        return f"Sacrifice {counted_other['count']} {counted_other['quality']}", True
    counted_exile = _COUNTED_OTHER_GRAVEYARD_EXILE.fullmatch(clause)
    if counted_exile is not None:
        if counted_exile["quality"].casefold() == "cards":
            # The unqualified pool excludes the activating graveyard object.
            # Do not infer that origin from generic exile costs on other abilities.
            from ..self_zone_move import compile_self_zone_move

            move = compile_self_zone_move(ability) if ability is not None else None
            if move is None or move.origin != "graveyard":
                return clause, False
        return f"Exile {counted_exile['count']} {counted_exile['quality']} from your graveyard", True
    another_exile = _ANOTHER_GRAVEYARD_EXILE.fullmatch(clause)
    if another_exile is not None:
        quality = another_exile.group("quality")
        article = "an" if quality[0].casefold() in "aeiou" else "a"
        return f"Exile {article} {quality} from your graveyard", True
    match = _ANOTHER_SACRIFICE.fullmatch(clause)
    if match is None:
        return clause, False
    quality = match.group("quality")
    article = "an" if quality[0].casefold() in "aeiou" else "a"
    return f"Sacrifice {article} {quality}", True


def _zone_change_descriptor(cost_text: str, *, ability: ActivatedAbility | None = None) -> dict[str, object] | None:
    pair = re.fullmatch(
        r"Sacrifice (?:another creature or (?:an (artifact|enchantment)|a (Treasure)|(token|Vehicle))"
        r"|an (artifact) or another creature)",
        " ".join(cost_text.split()), re.I,
    )
    if pair:
        quality = next(part for part in pair.groups() if part)
        return {"operation": SACRIFICE_ONE_COST, "count": 1, "another": False,
                "predicate": controlled_permanent_predicate().to_dict(),
                "predicate_union": another_creature_or(quality.casefold()).to_dict()}
    cost_clause, another = _activation_cost_clause(cost_text, ability=ability)
    if cost_clause.casefold().startswith("exile "):
        from ..native_rules import native
        from ..creature_subtypes import canonical_creature_subtype
        from ..object_predicate import ObjectQuerySpec

        raw = native.activation_graveyard_subtype(cost_clause)
        if raw == "land":
            predicate = ObjectQuerySpec(zones=("graveyard",), owner="$actor", known_to_actor=True,
                                        types_all=("land",))
            return {"operation": EXILE_ONE_FROM_GRAVEYARD_COST, "predicate": predicate.to_dict(), "another": False}
        if raw and (subtype := canonical_creature_subtype(raw)):
            predicate = ObjectQuerySpec(zones=("graveyard",), owner="$actor", known_to_actor=True,
                                        subtypes_all=(subtype,))
            return {"operation": EXILE_ONE_FROM_GRAVEYARD_COST, "predicate": predicate.to_dict(), "another": False}
    if cost_clause.casefold().startswith("discard "):
        from ..creature_subtypes import canonical_creature_subtype
        from ..native_rules import native
        from ..object_predicate import ObjectQuerySpec

        raw = native.activation_discard_subtype(cost_clause)
        if raw and (subtype := canonical_creature_subtype(raw)):
            predicate = ObjectQuerySpec(zones=("hand",), owner="$actor", known_to_actor=True,
                                        subtypes_all=(subtype,))
            return {"operation": DISCARD_ONE_COST, "predicate": predicate.to_dict(), "another": False}
        if supertype := native.activation_discard_supertype(cost_clause):
            predicate = ObjectQuerySpec(zones=("hand",), owner="$actor", known_to_actor=True,
                                        supertypes_all=(supertype,))
            return {"operation": DISCARD_ONE_COST, "predicate": predicate.to_dict(), "another": False}
    other_art_or_crea = _COUNTED_OTHER_ARTIFACT_OR_CREATURE_SACRIFICE.fullmatch(cost_clause)
    if other_art_or_crea is not None:
        from .fixed_numbers import fixed_number

        predicate = replace(controlled_permanent_predicate(), types_any=("artifact", "creature"))
        return {
            "operation": SACRIFICE_ONE_COST,
            "predicate": predicate.to_dict(),
            "another": True,
            "count": fixed_number(other_art_or_crea["count"]),
        }
    if not another and cost_clause.casefold() == "sacrifice a creature of the chosen type":
        return {"operation": SACRIFICE_ONE_COST, "count": 1, "another": False,
                "schema_version": CHOSEN_TYPE_PRICE, "predicate": creature_predicate().to_dict()}
    pair = _LAND_SUBTYPE_PAIR.fullmatch(cost_clause)
    if pair is not None and not another:
        first, second = (pair[name].casefold() for name in ("first", "second"))
        if first != second:
            return {
                "operation": SACRIFICE_ONE_COST, "count": 2,
                "predicate": land_subtype_pair_predicate(first, second).to_dict(),
                "schema_version": LAND_SUBTYPE_PAIR_VERSION,
            }
    named = _NAMED_SIX_CREATURE_COST.fullmatch(cost_clause)
    if named is not None and not another and len(named["name"]) <= 200:
        return {
            "operation": SACRIFICE_ONE_COST, "count": 1 if named["single"] else 6,
            "predicate": named_creature_sacrifice_predicate().to_dict(),
            "schema_version": NAMED_SACRIFICE_COST_VERSION, NAMED_SACRIFICE_NAME_FIELD: named["name"],
        }
    union_match = _COLORED_OR_ARTIFACT_CREATURE_COST.fullmatch(cost_clause)
    if union_match is not None:
        union = colored_or_artifact_creature_sacrifice(_COLOR_WORDS[union_match['color'].casefold()])
        return {
            "operation": SACRIFICE_ONE_COST,
            "predicate": controlled_permanent_predicate().to_dict(),
            "predicate_union": union.to_dict(),
            "another": another,
            "count": 1,
        }
    if re.fullmatch(r'Sacrifice a creature with defender',cost_clause,re.I):
        from ..keyword_sacrifice_cost_model import KEYWORD_SACRIFICE_COST_VERSION, keyword_sacrifice_predicate
        return {'operation':SACRIFICE_ONE_COST,'predicate':keyword_sacrifice_predicate('defender').to_dict(),
            'another':another,'count':1,'schema_version':KEYWORD_SACRIFICE_COST_VERSION}
    clause = (
        "As an additional cost to cast this spell, "
        + cost_clause
        + "."
    )
    sacrifice = fixed_sacrifice_additional_cost_template(clause)
    if sacrifice is not None:
        return {
            "operation": SACRIFICE_ONE_COST,
            "predicate": dict(sacrifice.descriptor["predicate"]),
            "another": another, "count": 1,
        }
    template = fixed_zone_change_additional_cost_template(clause, allow_counted=True)
    if template is not None:
        return {**dict(template.descriptor), "another": another}
    return None


def fixed_activated_zone_change_cost(
    ability: ActivatedAbility,
) -> ActivatedAbility:
    """Lower one independently closed selected-object cost on an activation."""
    from ..rules.linked_vehicle_token import recompile_cost

    vehicle = recompile_cost(ability)
    if vehicle is not ability:
        return vehicle
    mana_discard = (ability.mana_ability and len(ability.choices) == 1
                    and ability.choices[0].kind == "discard"
                    and "discard a card" in (clause.strip().casefold() for clause in ability.cost_text.split(",")))
    source_and_token_sacrifice = (
        ability.sacrifice_source
        and not ability.choices
        and len(ability.uncompiled_costs) == 1
        and bool(re.fullmatch(
            r"Sacrifice (?:two|three|four|five|six|seven|eight|nine|ten|thirteen|[2-9]|1[0-9]|20) "
            r"(?:Blood|Clue|Food|Treasure) tokens",
            ability.uncompiled_costs[0].strip(),
            re.I,
        ))
    )
    if (
        len(ability.choices) > 1
        or ability.discard_source
        or (ability.sacrifice_source and not mana_discard and not source_and_token_sacrifice)
        or ability.exile_source
    ):
        return ability
    if not ability.choices and tuple(part.casefold() for part in ability.uncompiled_costs) == ("forage",):
        from ..rules.forage import FORAGE_COST_KIND, validate_forage_activation
        from ..rules.forage_mana import forage_mana_text

        if (forage_mana_text(ability.cost_text, ability.effect_text)
                or re.fullmatch(r"(?:\{[0-9]+\}|\{[WUBRGC]\})+,\s*Forage", ability.cost_text.strip(), re.I)):
            candidate = replace(ability, choices=(CostChoice(kind=FORAGE_COST_KIND),), uncompiled_costs=())
            try:
                validate_forage_activation(candidate)
            except ValueError:
                return ability
            return candidate
    from ..paid_activation_card_types import COST_KIND, COST_TEXT
    from ..rules.activation.bounded_type_sacrifice import validate_paid_type_ability

    if not ability.choices and ability.uncompiled_costs and ability.cost_text == COST_TEXT:
        candidate = replace(ability, choices=(CostChoice(kind=COST_KIND, count=3),), uncompiled_costs=())
        try:
            validate_paid_type_ability(candidate)
        except ValueError:
            return ability
        return candidate
    from ..rules.matching_discard_counter import COST_TEXT as MATCHING_DISCARD, cost_matches

    if cost_matches(ability) and tuple(value.casefold() for value in ability.uncompiled_costs) == (MATCHING_DISCARD,):
        ordinary = replace(ability, uncompiled_costs=("Discard a card",))
        return fixed_activated_zone_change_cost(ordinary)
    legacy_choice = ability.choices[0] if ability.choices else None
    if legacy_choice is not None:
        if (
            legacy_choice.predicate is not None
            or ability.uncompiled_costs
        ):
            return ability
        descriptors = tuple(
            descriptor
            for clause in ability.cost_text.split(",")
            if (descriptor := _zone_change_descriptor(clause, ability=ability)) is not None
        )
        descriptor = descriptors[0] if len(descriptors) == 1 else None
    else:
        descriptor = (
            _zone_change_descriptor(ability.uncompiled_costs[0], ability=ability)
            if len(ability.uncompiled_costs) == 1
            else None
        )
    if descriptor is None:
        return ability
    operation = str(descriptor["operation"])
    if ability.mana_ability and (
        (operation != SACRIFICE_ONE_COST and not (mana_discard and operation == DISCARD_ONE_COST))
        or descriptor.get("schema_version") == LAND_SUBTYPE_PAIR_VERSION
    ):
        return ability
    another = descriptor.get("another") is True or source_and_token_sacrifice
    contract = FIXED_ZONE_CHANGE_COST_CONTRACTS.get(operation)
    predicate = descriptor.get("predicate")
    union = descriptor.get("predicate_union")
    count = descriptor.get('count', 1)
    if contract is None or not isinstance(predicate, dict):
        return ability
    if union is not None:
        from .paid_sacrifice_amount_templates import has_paid_creature_mana_value_output

        if union["schema_version"] == ANOTHER_CREATURE_ALTERNATIVE_VERSION:
            if ability.mana_ability or ability.zones != ("battlefield",):
                return ability
        elif not ability.mana_ability or not has_paid_creature_mana_value_output(ability.effect_text):
            return ability
    if legacy_choice is not None and (
        legacy_choice.kind
        != {
            DISCARD_ONE_COST: "discard",
            RETURN_ONE_TO_OWNER_HAND_COST: "return",
            SACRIFICE_ONE_COST: "sacrifice",
        }.get(operation)
        or legacy_choice.zone != contract[0]
        or legacy_choice.count != count
    ):
        return ability
    return replace(
        ability,
        choices=(
            CostChoice(
                kind=operation,
                count=count,
                zone=contract[0],
                another=another,
                predicate=FrozenMap(predicate),
                predicate_union=FrozenMap(union) if isinstance(union, dict) else None,
                return_schema_version=(7 if descriptor.get('schema_version') == 7 else None),
                sacrifice_schema_version=(
                    descriptor["schema_version"] if descriptor.get("schema_version") in {8, NAMED_SACRIFICE_COST_VERSION, LAND_SUBTYPE_PAIR_VERSION, CHOSEN_TYPE_PRICE}
                    else None
                ),
                sacrifice_name=descriptor.get(NAMED_SACRIFICE_NAME_FIELD),
            ),
        ),
        uncompiled_costs=(),
    )


__all__ = ["fixed_activated_zone_change_cost"]
