from __future__ import annotations

"""Typed announced activation X, priced by the existing activation owner."""

import re

ANNOUNCED_ACTIVATION_X_CAPABILITY = 'activation.mana_cost.announced_x'
ANNOUNCED_ACTIVATION_X_SACRIFICE_CAPABILITY = 'activation.mana_cost.announced_x_source_sacrifice'
ANNOUNCED_ACTIVATION_X_SOURCE_DISCARD_CAPABILITY = 'activation.mana_cost.announced_x_source_discard'
ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY = 'activation.mana_cost.announced_x_source_exile'
ANNOUNCED_ACTIVATION_X_FIELD = 'announced_x_symbols'
CONTROLLED_LAND_RETURN_X_COST = "{X}{W}, Return a land you control to its owner's hand"
DESERT_COPY_COST = "{X}{2}, {T}, Sacrifice a Desert"
ARTIFACT_TAP_X_COST = "{X}, {T}, Tap X untapped artifacts you control"
ARTIFACT_TAP_X_RESULT = "Target opponent loses X life."
ARTIFACT_TAP_X_CAPABILITY = "activated.necron_overlord.tap_x_artifacts_lose_life"
_HYBRID_CREATURE_SACRIFICE = re.compile(
    r"\{X\}\{(?P<first>[WUBRG])/(?P<second>[WUBRG])\}, \{T\}, Sacrifice another creature"
)


def activation_x_hybrid_sacrifice_options(cost_text, mana):
    """Return the two X=0 arms for exactly one ordinary colored hybrid."""
    match = _HYBRID_CREATURE_SACRIFICE.fullmatch(cost_text)
    if match is None or match["first"] == match["second"]:
        return ()
    from .activation_mana_cost import fixed_complex_activation_mana_options

    return fixed_complex_activation_mana_options(mana, (f"{match['first']}/{match['second']}",))


def validate_activation_x_hybrid_sacrifice(ability) -> None:
    from .activation_cost_choice import CostChoice
    from .object_predicate import ObjectQuerySpec
    from .replacement.immutable import FrozenMap

    expected = CostChoice(kind="sacrifice_one", another=True, predicate=FrozenMap(
        ObjectQuerySpec(zones=("battlefield",), controller="$actor", known_to_actor=True,
                        types_any=("creature",)).to_dict()))
    if (ability.announced_x_symbols != 1 or not ability.sorcery_speed or ability.choices != (expected,)
            or ability.mana_cost_options != activation_x_hybrid_sacrifice_options(ability.cost_text, ability.mana)):
        raise ValueError("Hybrid activation X requires its exact sorcery-speed tap and other-creature price")


def controlled_land_return_x_choice():
    from .activation_cost_choice import CostChoice
    from .object_predicate import ObjectQuerySpec
    from .replacement.immutable import FrozenMap

    return CostChoice(kind="return_one_to_owner_hand", predicate=FrozenMap(
        ObjectQuerySpec(zones=("battlefield",), types_all=("land",), controller="$actor", known_to_actor=True).to_dict()))


def has_controlled_land_return_x_price(ability):
    return (ability.cost_text == CONTROLLED_LAND_RETURN_X_COST
            and ability.choices == (controlled_land_return_x_choice(),))


def announced_artifact_tap_choice(ability):
    if not ability.choices:
        return None
    from .activation_cost_choice import ANNOUNCED_ARTIFACT_TAP_KIND

    return next((c for c in ability.choices if c.kind == ANNOUNCED_ARTIFACT_TAP_KIND), None)


def announced_artifact_tap_dependencies(program):
    """Bind the catalog, price, target and one stack-X loss as a single contract."""
    from collections.abc import Mapping
    from .activation_cost_choice import ANNOUNCED_ARTIFACT_TAP_KIND

    price = getattr(program, "cost_schema", None) or {}
    catalog = tuple(row.get("ability") for row in getattr(program, "handlers", ())
                    if row.get("handler_id") == "activation.catalog.pinned.v1")

    def carries_tap(value, text_key, kind_key):
        return isinstance(value, Mapping) and (
            value.get(text_key) == ARTIFACT_TAP_X_COST
            or any(isinstance(row, Mapping) and row.get(kind_key) == ANNOUNCED_ARTIFACT_TAP_KIND
                   for row in value.get("choices") or ())
        )

    if (ARTIFACT_TAP_X_CAPABILITY not in getattr(program, "capability_dependencies", ())
            and not carries_tap(price, "text", "k")
            and not any(carries_tap(row, "cost_text", "kind") for row in catalog)):
        return ()
    from .abilities import ActivatedAbility
    from .query_effect_amount_model import CastXAmountSpec
    from .replacement.immutable import thaw_value
    from .util import stable_json

    if (program.event != "activate" or program.active_zone != "battlefield"
            or len(catalog) != 1 or len(program.handlers) != 1 or not isinstance(catalog[0], Mapping)):
        raise ValueError("A selected artifact tap needs its battlefield activation catalog")
    # The printed price is {X} with no fixed component. Neither serialized
    # view is an independent authority for the other, even when they agree.
    fixed_mana = {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}
    descriptor = thaw_value(catalog[0])
    if (not isinstance(price, Mapping) or price.get("announced_x_symbols") != 1
            or descriptor.get("announced_x_symbols") != 1 or not price.get("choices")
            or not descriptor.get("choices")):
        raise ValueError("The selected artifact tap lost its announced price marker")
    if (stable_json(descriptor.get("mana")) != stable_json(fixed_mana)
            or stable_json(thaw_value(price.get("mana"))) != stable_json(fixed_mana)):
        raise ValueError("Announced artifact taps have no fixed mana component")
    ability = ActivatedAbility.from_dict(descriptor)
    choice = announced_artifact_tap_choice(ability)
    if choice is None:
        raise ValueError("The catalog lost its selected artifact tap")
    expected = {
        "text": ARTIFACT_TAP_X_COST, "mana": fixed_mana, "complex_symbols": [],
        "tap_source": True, "untap_source": False, "discard_source": False, "sacrifice_source": False,
        "exile_source": False, "life_payment": 0, "energy_payment": 0, "loyalty_delta": None,
        "source_counter_removal_cost": None, "choices": [choice.compact()], "uncompiled_costs": [],
        "announced_x_symbols": 1,
    }
    target = {"zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": 1}
    loss = {"op": "lose_life", "player": "$target.0", "amount": CastXAmountSpec().to_dict()}
    if (stable_json(thaw_value(price)) != stable_json(expected)
            or stable_json(thaw_value(program.target_schema)) != stable_json(target)
            or stable_json(thaw_value(program.effects)) != stable_json([loss])):
        raise ValueError("Selected artifact taps require the exact X price and targeted opponent life loss")
    return ARTIFACT_TAP_X_CAPABILITY, ANNOUNCED_ACTIVATION_X_CAPABILITY


def validate_desert_copy_cost(ability):
    """The selected Desert can be the tapped source itself."""
    from .activation_cost_choice import CostChoice
    from .object_predicate import ObjectQuerySpec
    from .replacement.immutable import FrozenMap

    predicate = ObjectQuerySpec(zones=("battlefield",), controller="$actor", known_to_actor=True,
                                subtypes_all=("desert",))
    sacrifice = CostChoice(kind="sacrifice_one", predicate=FrozenMap(predicate.to_dict()))
    if (ability.cost_text != DESERT_COPY_COST or ability.announced_x_symbols != 1
            or ability.announced_x_minimum or ability.choices != (sacrifice,)
            or ability.zones != ("battlefield",) or not ability.sorcery_speed
            or not ability.tap_source or ability.sacrifice_source or ability.activation_conditions
            or ability.activation_limit is not None or ability.mana_cost_options or ability.mana_ability):
        raise ValueError("The announced copy requires a tap, X plus two and a controlled Desert at sorcery speed")


def validate_activation_x_selected_cost(ability):
    from .native_rules import native

    if ability.cost_text == DESERT_COPY_COST:
        validate_desert_copy_cost(ability)
        return

    if ability.cost_text == ARTIFACT_TAP_X_COST:
        if (len(ability.choices) != 1 or not announced_artifact_tap_choice(ability)
                or ability.effect_text != ARTIFACT_TAP_X_RESULT or ability.zones != ("battlefield",)
                or ability.tap_source is not True or ability.announced_x_symbols != 1
                or ability.announced_x_minimum or ability.sorcery_speed or ability.activation_limit is not None
                or ability.activation_conditions or ability.discard_source or ability.exile_source
                or ability.mana_cost_options or ability.mana_ability):
            raise ValueError("Announced artifact tap requires its exact activation price and result")
        return
    if native.is_graveyard_artifact_copy_price(ability.cost_text):
        from .rules.announced_artifact_copy import paid_graveyard_copy_ability

        if not paid_graveyard_copy_ability(ability):
            raise ValueError("The announced graveyard exile requires its exact cost and token result")
        return
    if ability.cost_text == CONTROLLED_LAND_RETURN_X_COST:
        if not has_controlled_land_return_x_price(ability):
            raise ValueError("Activation X requires its exact controlled land return")
    else:
        from .activation_x_discard import validate_activation_x_discard
        validate_activation_x_discard(ability)


def activation_x_symbols(cost_text: str, *, allow_source_sacrifice: bool = False,
        allow_fixed_discard: bool = False, allow_source_discard: bool = False,
        allow_controlled_land_return: bool = False, allow_source_exile: bool = False) -> int | None:
    from .native_rules import native

    if native.is_graveyard_artifact_copy_price(cost_text):
        return 1
    if cost_text in (ARTIFACT_TAP_X_COST, DESERT_COPY_COST):
        return 1
    if allow_controlled_land_return and cost_text == CONTROLLED_LAND_RETURN_X_COST:
        return 1
    if allow_source_exile:
        exile_match = re.fullmatch(
            r"(?P<prefix>.+?), Exile (?:this card from your graveyard|this (?:artifact|battle|creature|enchantment|land|permanent|planeswalker)|[A-Z][^$,:;]*)",
            cost_text,
        )
        if exile_match is not None:
            cost_text = exile_match["prefix"]
            allow_source_sacrifice = allow_fixed_discard = allow_source_discard = False
    if allow_source_discard:
        suffix = ', Discard this card'
        if not cost_text.endswith(suffix):
            return None
        cost_text = cost_text[:-len(suffix)]
        allow_source_sacrifice = allow_fixed_discard = False
    from .activation_x_discard import activation_x_discard_count
    if allow_fixed_discard and activation_x_discard_count(cost_text) is not None:
        cost_text = cost_text.rpartition(', Discard ')[0]
        allow_source_sacrifice = False
    from .util import ORDINARY_VARIABLE_MANA_PATTERN
    pattern = ORDINARY_VARIABLE_MANA_PATTERN + r'(?:, \{T\})?'
    if allow_source_sacrifice:
        pattern += r'(?:, Sacrifice this (?:artifact|battle|creature|enchantment|land|permanent|planeswalker))?'
    if not re.fullmatch(pattern, cost_text):
        return None
    count = cost_text.count('{X}')
    return count or None


def activation_x_capabilities(*, symbols: int | None, sacrifice_source: bool,
        discard_cards: bool = False, discard_source: bool = False, exile_source: bool = False) -> tuple[str, ...]:
    if symbols is None:
        return ()
    from .activation_x_discard import ANNOUNCED_X_DISCARD_CAPABILITY
    return (ANNOUNCED_ACTIVATION_X_CAPABILITY,) + (
        (ANNOUNCED_ACTIVATION_X_SACRIFICE_CAPABILITY,) if sacrifice_source else ()) + (
        (ANNOUNCED_X_DISCARD_CAPABILITY, 'activation.selected_zone_change.fixed') if discard_cards else ()) + (
        (ANNOUNCED_ACTIVATION_X_SOURCE_DISCARD_CAPABILITY,) if discard_source else ()) + (
        (ANNOUNCED_ACTIVATION_X_EXILE_CAPABILITY,) if exile_source else ())


def activation_x_origin_is_supported(ability) -> bool:
    if ability.zones == ('battlefield',):
        return ability.discard_source is False
    if ability.zones == ('graveyard',):
        return (ability.exile_source is True and ability.tap_source is False
            and ability.sacrifice_source is False and ability.discard_source is False
            and not ability.choices)
    return (ability.zones == ('hand',) and ability.discard_source is True
        and ability.tap_source is False and ability.sacrifice_source is False and not ability.choices)


def source_discard_activation_x_program_dependencies(program) -> tuple[str, ...]:
    """Infer the new composition from its typed price, independent of annotations."""
    from collections.abc import Mapping
    cost = getattr(program, 'cost_schema', None)
    if (not isinstance(cost, Mapping) or cost.get('discard_source') is not True
            or cost.get(ANNOUNCED_ACTIVATION_X_FIELD) is None):
        return ()
    symbols = cost[ANNOUNCED_ACTIVATION_X_FIELD]
    if (program.event != 'activate' or program.active_zone != 'hand'
            or type(symbols) is not int or symbols < 1
            or activation_x_symbols(str(cost.get('text') or ''), allow_source_discard=True) != symbols
            or any(cost.get(name, False) is not False for name in
                ('tap_source', 'untap_source', 'sacrifice_source', 'exile_source'))
            or any(cost.get(name) for name in ('choices', 'uncompiled_costs', 'mana_cost_options',
                'waterbend', 'life_payment', 'energy_payment', 'random_discard_payment',
                'loyalty_delta', 'source_counter_removal_cost'))):
        raise ValueError('Hand-source activation X requires its closed self-discard price and hand origin')
    from .util import mana_cost_to_vector
    expected, _ = mana_cost_to_vector(cost['text'])
    mana = cost.get('mana')
    if (not isinstance(mana, Mapping)
            or any(type(value) is not int or value < 0 for value in mana.values())
            or any(mana.get(key, 0) != expected.get(key, 0) for key in set(mana) | set(expected))):
        raise ValueError('Hand-source activation X fixed mana differs from its typed price')
    from .cycling_abilities import VARIABLE_CYCLING_HANDLER_ID

    if any(isinstance(descriptor, Mapping) and descriptor.get("handler_id") == VARIABLE_CYCLING_HANDLER_ID
           for descriptor in getattr(program, "handlers", ())):
        from .rules.cycling_activation_x import variable_cycling_payment_program_dependencies

        return variable_cycling_payment_program_dependencies(program)
    return (ANNOUNCED_ACTIVATION_X_CAPABILITY, ANNOUNCED_ACTIVATION_X_SOURCE_DISCARD_CAPABILITY)


def positive_source_animation(text):
    return " ".join(text.replace("’", "'").casefold().split()) == (
        "until end of turn, this land becomes an x/x green hydra creature. "
        "it's still a land. x can't be 0."
    )


def positive_animation_effect():
    from .resolution_characteristic_model import (
        CHARACTERISTIC_OPERATION, DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION,
        FixedResolutionCharacteristicsSpec, DerivedResolutionCharacteristicsSpec,
    )
    from .query_effect_amount_model import CastXAmountSpec

    settings = FixedResolutionCharacteristicsSpec(
        card_types=("Creature",), creature_subtypes=("Hydra",), colors=("G",),
        retain_types=True, retain_creature_subtypes=True,
    )
    return {"op": CHARACTERISTIC_OPERATION, "schema_version": DERIVED_CHARACTERISTIC_INSTRUCTION_VERSION,
            "characteristics": DerivedResolutionCharacteristicsSpec(settings, CastXAmountSpec()).to_dict(),
            "card": "$source.zone_object"}



def validate_activation_x_ability(ability) -> None:
    if announced_artifact_tap_choice(ability) and (
            ability.announced_x_symbols is None or ability.cost_text != ARTIFACT_TAP_X_COST):
        raise ValueError("The selected artifact tap must be bound to the announced activation X")
    symbols = ability.announced_x_symbols
    minimum = ability.announced_x_minimum
    if ability.linked_exile_mana_value is not False:
        from .rules.imprint_tokens import defined_price
        if (ability.linked_exile_mana_value is not True or not defined_price(ability)
                or symbols is not None or ability.complex_symbols or type(minimum) is not int or minimum):
            raise ValueError("Defined activation X requires its exact linked-exile price")
        return
    if (type(minimum) is not int or minimum not in {0, 1}
            or minimum and not (symbols == 1 and ability.cost_text == "{X}{G}"
                                and ability.zones == ("battlefield",) and not ability.tap_source
                                and positive_source_animation(ability.effect_text))
            and (symbols != 2 or ability.cost_text != "{X}{X}, {T}"
                            or not ability.tap_source or ability.zones != ("battlefield",))):
        raise ValueError("A positive announced activation X requires its exact double-X tap cost")
    if symbols is None:
        if '{X}' in ability.cost_text.upper() and 'X' not in ability.complex_symbols:
            raise ValueError('An X activation cost requires its retained typed price binding')
        return
    hybrid = bool(ability.mana_cost_options)
    if hybrid:
        validate_activation_x_hybrid_sacrifice(ability)
    else:
        ordinary_symbols = activation_x_symbols(ability.cost_text, allow_source_sacrifice=True,
            allow_fixed_discard=True, allow_source_discard=ability.discard_source is True,
            allow_controlled_land_return=has_controlled_land_return_x_price(ability),
            allow_source_exile=ability.exile_source is True)
        if ordinary_symbols != symbols:
            raise ValueError('Announced activation X requires its exact printed symbols')
    from .rules.paid_x_combination_mana import is_ability as is_paid_x_mana, validate_ability as validate_paid_x_mana
    paid_x_mana = is_paid_x_mana(ability)
    if paid_x_mana:
        validate_paid_x_mana(ability)
    if (type(symbols) is not int or symbols <= 0
            or not activation_x_origin_is_supported(ability) or (ability.mana_ability and not paid_x_mana)
            or ability.complex_symbols or ability.uncompiled_costs
            or ability.waterbend is not None
            or (ability.exile_source and (ability.sacrifice_source or ability.discard_source))
            or ability.untap_source or ability.life_payment or ability.energy_payment or ability.random_discard_payment
            or ability.loyalty_delta is not None or ability.source_counter_removal_cost is not None):
        raise ValueError('Announced activation X requires a closed ordinary mana cost')
    from .util import mana_cost_to_vector
    expected, _ = mana_cost_to_vector(ability.cost_text)
    if (any(type(amount) is not int for amount in ability.mana.values())
            or not set(ability.mana) <= set(expected)
            or any(ability.mana.get(key, 0) != amount for key, amount in expected.items())):
        raise ValueError('Activation X fixed mana must match its canonical printed cost')
    if ability.tap_source != ('{T}' in ability.cost_text):
        raise ValueError('Activation X tap obligation must match its printed cost')
    if ability.sacrifice_source != (', Sacrifice this ' in ability.cost_text):
        raise ValueError('Activation X sacrifice obligation must match its printed cost')
    if not hybrid:
        validate_activation_x_selected_cost(ability)


def exact_mana_only_x_activation_cost(cost) -> bool:
    from collections.abc import Mapping

    from .replacement.immutable import thaw_value

    expected = {
        "text": "{X}", "mana": dict.fromkeys(("GENERIC", *"WUBRGC"), 0),
        "complex_symbols": [], "tap_source": False, "untap_source": False,
        "discard_source": False, "sacrifice_source": False, "exile_source": False,
        "life_payment": 0, "energy_payment": 0, "loyalty_delta": None,
        "source_counter_removal_cost": None, "choices": [], "uncompiled_costs": [],
        "announced_x_symbols": 1,
    }
    if not isinstance(cost, Mapping):
        return False
    mana = cost.get("mana")
    return (isinstance(mana, Mapping) and all(type(amount) is int for amount in mana.values())
            and all(type(cost.get(key)) is type(value) for key, value in expected.items()
                    if type(value) in (int, bool))
            and thaw_value(cost) == expected)


def activation_x_minimum(ability):
    """Use the legal lower bound for both target hints and payment."""
    from .rules.casting_additional_costs import valid_announced_x
    from .rules.announced_artifact_sacrifice_return import has_announced_artifact_sacrifice

    minimum = ability.announced_x_minimum
    if not valid_announced_x(minimum):
        raise ValueError("Invalid activation X minimum")
    return max(1, minimum) if has_announced_artifact_sacrifice(ability) else minimum


_UNBOUND_Y_KEYS = frozenset({"y", "y_value", "y_val", "declared_y", "variable_y"})


def has_unbound_cost_variable(response):
    """Both proposals currently price X alone, including delegated choices."""
    from collections.abc import Mapping

    if not isinstance(response, Mapping):
        return False
    return any(
        isinstance(key, str) and key.casefold().replace("-", "_") in _UNBOUND_Y_KEYS
        for key in response
    )


def activation_x_binding(ability, response):
    """Only a compiled cost with a controller choice can bind the pilot's X."""
    from .rules.casting_additional_costs import AdditionalCostError, CostXBinding

    from collections.abc import Mapping

    if not isinstance(response, Mapping):
        raise ValueError("Activation declaration requires a mapping")
    required = ability.chooses_activation_x
    minimum = activation_x_minimum(ability) if required else 0
    try:
        binding = CostXBinding.controller_choice(response.get("x"), required=required, minimum=minimum)
        if binding is None:
            return None
    except AdditionalCostError as exc:
        domain = "positive" if minimum else "nonnegative"
        raise ValueError(f"Activation X must be an explicit {domain} integer") from exc
    return binding


def chosen_activation_x(ability, response) -> int | None:
    binding = activation_x_binding(ability, response)
    return binding.value if binding is not None else None


def bind_activation_target_cardinality(ability, schema, response, *, hint=False, target_limit=None):
    from collections.abc import Mapping
    from .target_cardinality import AnnouncedTargetCardinality, bind_announced_target_schema
    if not isinstance(schema, Mapping) or 'count_parameter' not in schema:
        return schema
    if AnnouncedTargetCardinality.from_dict(schema['count_parameter']).parameter == 'any_number':
        if type(target_limit) is not int or target_limit < 0:
            raise ValueError('Any-number targets require the authoritative object bound')
        return bind_announced_target_schema(schema, target_limit)
    if not ability.chooses_activation_x:
        raise ValueError('Variable target cardinality requires the typed activation-X cost')
    value = activation_x_minimum(ability) if hint else chosen_activation_x(ability, response)
    return bind_announced_target_schema(schema, value)
