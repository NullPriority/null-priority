"""Freeze a selected permanent's battlefield mana value for one library result."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..activation_cost_choice import CostChoice
from ..activation_mana_cost import ActivationManaCostOption, fixed_complex_activation_mana_options
from ..errors import GameRuleError
from ..library_search_model import PAID_ARTIFACT_SEARCH_VERSION
from ..object_predicate import ObjectQuerySpec
from ..shared_creature_type_model import canonical_creature_types
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import FrozenMap, thaw_value
from ..scalar_effect_amount_model import PaidSacrificeManaValueSnapshot


PAID_ARTIFACT_SEARCH_CAPABILITY = "library.search.paid_artifact_mana_value_plus_one"
PAID_ARTIFACT_SEARCH_MECHANIC = "paid-artifact-mana-value-library-search"
PAID_ARTIFACT_SEARCH_TEMPLATE = "paid-artifact-mana-value-library-search-v1"
PAID_CREATURE_PLUS_ONE_CAPABILITY = "library.search.paid_creature_mana_value_plus_one"
_PAID_CREATURE_PLUS_ONE_MECHANIC = "paid-creature-mana-value-plus-one-library-search"
_PAID_CREATURE_PLUS_ONE_TEMPLATE = f"{_PAID_CREATURE_PLUS_ONE_MECHANIC}-v1"
PAID_ARTIFACT_SEARCH_CONTEXT = "paid_artifact_search"
_SEARCH_CAPABILITIES = {
    "artifact": PAID_ARTIFACT_SEARCH_CAPABILITY, "creature": PAID_CREATURE_PLUS_ONE_CAPABILITY,
}
_SEARCH_MECHANICS = {
    "artifact": PAID_ARTIFACT_SEARCH_MECHANIC, "creature": _PAID_CREATURE_PLUS_ONE_MECHANIC,
}
_SEARCH_TEMPLATES = {
    "artifact": PAID_ARTIFACT_SEARCH_TEMPLATE, "creature": _PAID_CREATURE_PLUS_ONE_TEMPLATE,
}


@dataclass(frozen=True, slots=True)
class _PaidSacrificeSearchPrice:
    mana_symbol: str
    mana_quantity: int
    card_type: str
    pronoun: str
    another: bool = False
    mana_options: tuple[ActivationManaCostOption, ...] = ()
    shared_type: bool = False

    @property
    def mana(self):
        return {self.mana_symbol: self.mana_quantity} if self.mana_quantity else {}

    @property
    def choice(self) -> CostChoice:
        predicate = ObjectQuerySpec(
            zones=("battlefield",), controller="$actor", types_any=(self.card_type,), known_to_actor=True,
        )
        return CostChoice("sacrifice_one", another=self.another, predicate=FrozenMap(predicate.to_dict()))


_SEARCH_PRICES = (
    _PaidSacrificeSearchPrice("GENERIC", 0, "creature", "that card", another=True),
    _PaidSacrificeSearchPrice("GENERIC", 2, "creature", "that card", shared_type=True),
    _PaidSacrificeSearchPrice("GENERIC", 2, "artifact", "that card", another=True),
    _PaidSacrificeSearchPrice("W", 1, "artifact", "it"),
    _PaidSacrificeSearchPrice("GENERIC", 1, "creature", "that card",
                              mana_options=fixed_complex_activation_mana_options({"GENERIC": 1}, ("G/P",))),
)


def is_paid_artifact_search(effect):
    return effect.get("op") == "search" and effect.get("schema_version") == PAID_ARTIFACT_SEARCH_VERSION


def paid_artifact_search_effect(*, bound=None, card_type="artifact"):
    selector = {"types": [card_type]}
    if bound is not None:
        selector["mana_value"] = {"equal": bound}
    return {
        "op": "search", "schema_version": PAID_ARTIFACT_SEARCH_VERSION, "zone": "library",
        "selector": selector, "destination": "battlefield", "count": {"minimum": 1, "maximum": 1},
        "reveal": False, "shuffle_after": True,
    }


def _shared_search_effect(*, bound=None, subtypes=()):
    effect = paid_artifact_search_effect(bound=bound, card_type="creature")
    effect["selector"]["share_paid_creature_type"] = True
    if bound is not None:
        effect["selector"]["subtypes_any"] = list(subtypes)
    return effect


def _search_card_type(effect):
    selector = effect.get("selector")
    types = selector.get("types") if isinstance(selector, Mapping) else None
    if (not isinstance(types, (list, tuple)) or len(types) != 1 or type(types[0]) is not str
            or types[0] not in _SEARCH_CAPABILITIES):
        raise ValueError("Paid sacrifice search requires its exact artifact or creature selector")
    return types[0]


def paid_sacrifice_search_capability(effect):
    return _SEARCH_CAPABILITIES[_search_card_type(effect)]


def validate_paid_artifact_search_effect(effect, *, materialized=False):
    card_type = _search_card_type(effect)
    if materialized:
        condition = effect["selector"].get("mana_value")
        bound = condition.get("equal") if isinstance(condition, Mapping) else None
        if type(bound) is not int or bound <= 0:
            raise ValueError("Paid sacrifice search requires an exact integer mana value after payment")
    else:
        bound = None
    if "share_paid_creature_type" in effect["selector"]:
        subtypes = effect["selector"].get("subtypes_any", ())
        if (effect["selector"]["share_paid_creature_type"] is not True
                or not isinstance(subtypes, (tuple, list)) or canonical_creature_types(subtypes) != tuple(subtypes)):
            raise ValueError("Shared-type searches require canonical creature types")
        expected = _shared_search_effect(bound=bound, subtypes=subtypes)
    else:
        expected = paid_artifact_search_effect(bound=bound, card_type=card_type)
    if type(effect.get("schema_version")) is not int or thaw_value(effect) != expected:
        raise ValueError("Paid sacrifice search requires its fixed private library and battlefield result")


def _fixed_search_price(cost) -> _PaidSacrificeSearchPrice | None:
    if not isinstance(cost, Mapping):
        return None
    fixed = {
        "tap_source": True, "untap_source": False, "sacrifice_source": False,
        "discard_source": False, "exile_source": False, "loyalty_delta": None, "source_counter_removal_cost": None,
        "life_payment": 0, "energy_payment": 0, "complex_symbols": [], "uncompiled_costs": [],
    }
    fields = set(fixed) | {"text", "mana", "choices"}
    if set(cost) not in (fields, fields | {"mana_cost_options"}) or not isinstance(cost["mana"], Mapping):
        return None
    mana = cost["mana"]
    if (set(mana) != {"GENERIC", *"WUBRGC"}
            or any(type(value) is not int or value < 0 for value in mana.values())
            or any(type(cost[key]) is not type(value) for key, value in fixed.items() if type(value) in (bool, int))
            or any(thaw_value(cost[key]) != value for key, value in fixed.items())):
        return None
    quantity = {key: value for key, value in mana.items() if value}
    choices = thaw_value(cost["choices"])
    options = thaw_value(cost.get("mana_cost_options"))
    return next((
        price for price in _SEARCH_PRICES
        if quantity == price.mana and choices == [price.choice.compact()]
        and ("mana_cost_options" in cost) == bool(price.mana_options)
        and options == ([option.to_dict() for option in price.mana_options] if price.mana_options else None)
    ), None)


def _ability_matches_paid_sacrifice_search(ability, price):
    return (
        ability.zones == ("battlefield",) and ability.sorcery_speed and not ability.mana_ability
        and ability.tap_source and {key: value for key, value in ability.mana.items() if value}
            == price.mana
        and ability.choices == (price.choice,) and ability.target_schema is None
        and ability.mana_cost_options == price.mana_options
        and ability.activation_limit is None and not ability.activation_conditions
        and not any((ability.untap_source, ability.sacrifice_source, ability.discard_source, ability.exile_source,
                     ability.complex_symbols, ability.uncompiled_costs,
                     ability.life_payment, ability.energy_payment, ability.source_counter_removal_cost,
                     ability.source_counter_placement_cost, ability.ability_local_mana_reduction,
                     ability.waterbend, ability.variable_colored_reveal_price, ability.mill_library_cost,
                     ability.generic_reduction_per_legendary_creature))
        and ability.loyalty_delta is None and ability.announced_x_symbols is None
    )


def paid_artifact_library_search_template(ability, text, *, public_timing, cost):
    price = _fixed_search_price(cost)
    if public_timing is not None or price is None or not _ability_matches_paid_sacrifice_search(ability, price):
        return None
    card_type = price.card_type
    from ..native_rules import native

    if not native.paid_sacrifice_search_clause(text, card_type, price.pronoun, price.shared_type):
        return None
    effect = _shared_search_effect() if price.shared_type else paid_artifact_search_effect(card_type=card_type)
    return _SEARCH_TEMPLATES[card_type], (effect,), None, (
        _SEARCH_MECHANICS[card_type],
    )


def paid_artifact_search_node_capabilities(*, effects, target_schema, mechanics, active_zone, cost_schema):
    if (len(effects) != 1 or target_schema is not None or active_zone != "battlefield"
            or not any(mechanic in mechanics for mechanic in _SEARCH_MECHANICS.values())):
        return ()
    effect = effects[0]
    validate_paid_artifact_search_effect(effect)
    card_type = _search_card_type(effect)
    price = _fixed_search_price(cost_schema)
    if price is None or price.card_type != card_type or _SEARCH_MECHANICS[card_type] not in mechanics:
        return ()
    if price.shared_type != ("share_paid_creature_type" in effect["selector"]):
        return ()
    dependencies = (paid_sacrifice_search_capability(effect), "library.search.fixed_counted",
                    "activation.selected_zone_change.fixed")
    return (*dependencies, "activation.mana_cost.fixed_complex") if price.mana_options else dependencies


def paid_artifact_search_runtime_dependencies(program):
    from .effect_shape_walkers import nested_effects

    if not any(mechanic in program.coverage for mechanic in _SEARCH_MECHANICS.values()) and not any(
        is_paid_artifact_search(effect) for effect in nested_effects((*program.effects, *program.handlers))
    ):
        return ()
    required = paid_artifact_search_node_capabilities(
        effects=program.effects, target_schema=program.target_schema, mechanics=program.coverage,
        active_zone=program.active_zone, cost_schema=program.cost_schema,
    )
    if (not required or program.event != "activate" or program.event_condition is not None
            or len(program.handlers) != 1):
        raise ValueError("Paid sacrifice search requires the complete sorcery-speed nonmana activation")
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler

    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    price = _fixed_search_price(program.cost_schema)
    if (price is None or ability.builtin_semantic_key != program.key
            or not _ability_matches_paid_sacrifice_search(ability, price)):
        raise ValueError("Paid sacrifice search requires its original activation catalog")
    return required


@dataclass(frozen=True)
class PaidArtifactSearchReceipt:
    ability_key: str
    source_logical_object_id: str
    payer: str
    paid_object_id: str
    snapshot: PaidSacrificeManaValueSnapshot
    creature_types: tuple[str, ...] | None = None

    def __post_init__(self):
        if self.creature_types is not None and (
            type(self.creature_types) is not tuple or canonical_creature_types(self.creature_types) != self.creature_types
        ):
            raise ValueError("Paid creature types must be canonical and unique")
        fields = (self.ability_key, self.source_logical_object_id, self.payer, self.paid_object_id)
        if (any(type(value) is not str or not value for value in fields)
                or not isinstance(self.snapshot, PaidSacrificeManaValueSnapshot)
                or not self.snapshot.logical_object_id.startswith(self.paid_object_id + "@")):
            raise ValueError("Paid artifact search receipt lost its original identities")

    def to_dict(self):
        return {
            "ability_key": self.ability_key, "source_logical_object_id": self.source_logical_object_id,
            "payer": self.payer, "paid_object_id": self.paid_object_id, "snapshot": self.snapshot.to_dict(),
            **({"creature_types": list(self.creature_types)} if self.creature_types is not None else {}),
        }

    @classmethod
    def from_dict(cls, value):
        fields = {"ability_key", "source_logical_object_id", "payer", "paid_object_id", "snapshot"}
        if isinstance(value, Mapping) and "creature_types" in value:
            if not isinstance(value["creature_types"], (tuple, list)):
                raise ValueError("Paid creature types must be an array")
            fields.add("creature_types")
            value = {**value, "creature_types": tuple(value["creature_types"])}
        if not isinstance(value, Mapping) or set(value) != fields:
            raise ValueError("Paid artifact search has no exact sacrifice receipt")
        return cls(**{**value, "snapshot": PaidSacrificeManaValueSnapshot.from_dict(value["snapshot"])})


def capture_paid_artifact_search_receipt(host, proposal, source, ability, response, program):
    from .activation_costs import activation_choice_candidates

    required = paid_artifact_search_runtime_dependencies(program)
    if not required or not set(required) <= set(program.capability_dependencies):
        raise ValueError("Paid sacrifice search lacks its trusted payment and result owner")
    price = _fixed_search_price(program.cost_schema)
    if (price is None or not _ability_matches_paid_sacrifice_search(ability, price)
            or "cost_cards" in response and "cost_objects" in response):
        raise ValueError("Paid artifact activation selection is unavailable or ambiguous")
    refs = response.get("cost_cards", response.get("cost_objects", ()))
    if (not isinstance(refs, (list, tuple)) or len(refs) != 1 or type(refs[0]) is not str
            or refs[0] not in activation_choice_candidates(host, proposal.seat, source, price.choice, ability=ability)):
        raise ValueError(f"Pay with exactly one legal {price.card_type} you control for this price")
    card = host._resolve_object(proposal.seat, refs[0], zones={"battlefield"})
    effective = host._effective_card_data(card)
    snapshot = PaidSacrificeManaValueSnapshot(card.logical_object_id, public_mana_value(effective))
    subtypes = None
    if price.shared_type:
        types, current, _ = host._type_parts(str(effective.get("type_line") or ""))
        if "creature" not in types:
            raise ValueError("The selected payment must still be a creature")
        subtypes = canonical_creature_types(current)
    receipt = PaidArtifactSearchReceipt(program.key, source.logical_object_id, proposal.seat, card.object_id, snapshot, subtypes)
    return PAID_ARTIFACT_SEARCH_CONTEXT, receipt.to_dict()


def validate_paid_artifact_search_payment(paid_objects, context):
    if context is not None and context[0] == PAID_ARTIFACT_SEARCH_CONTEXT:
        receipt = PaidArtifactSearchReceipt.from_dict(context[1])
        if tuple(paid_objects) != (receipt.paid_object_id,):
            raise GameRuleError("Paid artifact search did not commit its exact selected sacrifice")


def is_closed_paid_artifact_search_program(program):
    try:
        required = paid_artifact_search_runtime_dependencies(program)
    except (ValueError, TypeError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def materialize_paid_artifact_search(host, item, effect, *, already_materialized=False):
    try:
        receipt = PaidArtifactSearchReceipt.from_dict(item.context.get(PAID_ARTIFACT_SEARCH_CONTEXT))
        program = host.semantics.get(item.semantic_key)
        if (program is None or not host.semantic_program_is_current_trusted(program)
                or not paid_artifact_search_runtime_dependencies(program)
                or item.context.get("currently_resolving") is not True
                or item.context.get("source_logical_object_id") != receipt.source_logical_object_id
                or item.semantic_key != receipt.ability_key):
            raise ValueError("Paid artifact search lost its original resolving activation")
        if item.kind == "activated_ability_copy":
            if not item.context.get("copied_from_stack"):
                raise ValueError("Paid artifact search copy lost its original payment")
        elif item.kind != "activated_ability" or item.controller != receipt.payer:
            raise ValueError("Paid artifact search lost its original payer")
        value = receipt.snapshot.mana_value + 1
        original = program.effects[0]
        shared_type = "share_paid_creature_type" in original["selector"]
        if shared_type != (receipt.creature_types is not None):
            raise ValueError("The original payment and its creature-type receipt disagree")
        bounded = (_shared_search_effect(bound=value, subtypes=receipt.creature_types)
                   if shared_type else paid_artifact_search_effect(bound=value, card_type=_search_card_type(original)))
        if already_materialized:
            if thaw_value(effect) != bounded:
                raise ValueError("Resumed artifact search differs from the committed sacrifice")
        else:
            validate_paid_artifact_search_effect(effect)
            if thaw_value(effect) != thaw_value(original):
                raise ValueError("Paid sacrifice search differs from the original activation result")
        return bounded
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
