from __future__ import annotations

"""Typed selected activation costs and their serialized forms."""

from dataclasses import dataclass
from typing import Any, Mapping

from .native_rules import native as _native
from .rules.announced_subtype_sacrifice import ANNOUNCED_SUBTYPE_SACRIFICE_KIND, validate_announced_subtype_choice
from .rules.chosen_type_sacrifice import CHOSEN_TYPE_PRICE, validate_choice as validate_chosen_type_price
from .rules.land_subtype_sacrifice import (
    LAND_SUBTYPE_PAIR_VERSION, validate_land_subtype_pair_choice,
)
from .rules.named_sacrifice_cost_model import NAMED_SACRIFICE_COST_VERSION, NAMED_SACRIFICE_NAME_FIELD
from .rules.announced_hand_discard import ANNOUNCED_HAND_DISCARD_KIND, validate_announced_hand_discard_choice
from .replacement.immutable import FrozenMap, thaw_value


_COMMON_WIRE_FIELDS = (("kind", "k"), ("count", "n"), ("zone", "z"))
ANNOUNCED_ARTIFACT_TAP_KIND = "tap_announced_artifacts"
_CARD_TYPE_WIRE_FIELD = ("card_type", "t")
_ANOTHER_WIRE_FIELD = ("another", "other")
_OPTIONAL_WIRE_FIELDS = (
    ("predicate", "q", True),
    ("counter_amount", "amount", False),
    ("tap_schema_version", "tap_schema_version", False),
    ("return_schema_version", "return_schema_version", False),
    ("sacrifice_schema_version", "sacrifice_schema_version", False),
    ("predicate_union", "predicate_union", True),
    ("count_parameter", "count_parameter", False),
    (NAMED_SACRIFICE_NAME_FIELD, NAMED_SACRIFICE_NAME_FIELD, False),
)
_COST_CHOICE_WIRE_LAYOUT = (
    _COMMON_WIRE_FIELDS, _CARD_TYPE_WIRE_FIELD, _ANOTHER_WIRE_FIELD, _OPTIONAL_WIRE_FIELDS,
)
_MANDATORY_WIRE_FIELDS = frozenset(
    name for name, _ in (*_COMMON_WIRE_FIELDS, _CARD_TYPE_WIRE_FIELD, _ANOTHER_WIRE_FIELD)
)
_COST_CHOICE_SCHEMAS = frozenset(_MANDATORY_WIRE_FIELDS.union(additions) for additions in (
    (), ("predicate",), ("counter_amount",), ("predicate", "tap_schema_version"),
    ("predicate", "return_schema_version"), ("predicate", "sacrifice_schema_version"),
    ("predicate", "sacrifice_schema_version", NAMED_SACRIFICE_NAME_FIELD),
    ("predicate", "predicate_union"), ("predicate", "count_parameter"),
))
_NATIVE_COST_CHOICE_WIRE = getattr(_native, "wire_activation_cost_choice", None)
_COST_CHOICE_WIRE_NAMESPACE = globals()


def _cost_choice_wire(choice: CostChoice, *, compact: bool) -> dict[str, Any]:
    if _NATIVE_COST_CHOICE_WIRE is not None and type(choice) is CostChoice:
        return _NATIVE_COST_CHOICE_WIRE(
            choice, _COST_CHOICE_WIRE_LAYOUT, compact, _COST_CHOICE_WIRE_NAMESPACE,
        )
    index = int(compact)
    result = {names[index]: getattr(choice, names[0]) for names in _COMMON_WIRE_FIELDS}
    if not compact or getattr(choice, _CARD_TYPE_WIRE_FIELD[0]):
        result[_CARD_TYPE_WIRE_FIELD[index]] = getattr(choice, _CARD_TYPE_WIRE_FIELD[0])
    if not compact:
        result[_ANOTHER_WIRE_FIELD[0]] = getattr(choice, _ANOTHER_WIRE_FIELD[0])
    elif getattr(choice, _ANOTHER_WIRE_FIELD[0]):
        result[_ANOTHER_WIRE_FIELD[1]] = 1
    for field in _OPTIONAL_WIRE_FIELDS:
        if getattr(choice, field[0]) is not None:
            result[field[index]] = thaw_value(getattr(choice, field[0])) if field[2] else getattr(choice, field[0])
    return result


@dataclass(frozen=True, slots=True)
class CostChoice:
    kind: str
    count: int = 1
    zone: str = "battlefield"
    card_type: str | None = None
    another: bool = False
    predicate: FrozenMap | None = None
    counter_amount: int | None = None
    tap_schema_version: int | None = None
    return_schema_version: int | None = None
    sacrifice_schema_version: int | None = None
    predicate_union: FrozenMap | None = None
    count_parameter: str | None = None
    sacrifice_name: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, str) or not self.kind.strip():
            raise ValueError("cost choice kind must be a nonempty string")
        if self.kind == ANNOUNCED_SUBTYPE_SACRIFICE_KIND:
            if type(self.count) is not int:
                raise ValueError("The announced subtype choice count must be an integer")
            validate_announced_subtype_choice(self)
        elif self.kind == ANNOUNCED_HAND_DISCARD_KIND:
            validate_announced_hand_discard_choice(self)
        elif self.kind == ANNOUNCED_ARTIFACT_TAP_KIND:
            if (type(self.count) is not int or self.count != 0 or self.zone != "battlefield"
                    or self.card_type != "artifact" or self.another is not True
                    or any(v is not None for v in (
                        self.predicate, self.counter_amount, self.tap_schema_version, self.return_schema_version,
                        self.sacrifice_schema_version, self.predicate_union, self.count_parameter, self.sacrifice_name,
                    ))):
                raise ValueError("Announced tap requires the zero-minimum other-artifact choice")
        elif type(self.count) is not int or self.count < 1:
            raise ValueError("cost choice count must be a positive integer")
        if not isinstance(self.zone, str) or not self.zone.strip():
            raise ValueError("cost choice zone must be a nonempty string")
        if self.card_type is not None and (
            not isinstance(self.card_type, str) or not self.card_type.strip()
        ):
            raise ValueError("cost choice card_type must be null or nonempty")
        if type(self.another) is not bool:
            raise ValueError("cost choice another flag must be boolean")
        if self.tap_schema_version is not None and (
            type(self.tap_schema_version) is not int or self.tap_schema_version not in (3, 4)
            or self.kind != "tap" or self.predicate is None or self.card_type is not None
        ):
            raise ValueError("New tap-cost versions require an explicit typed tap choice")
        if self.return_schema_version is not None:
            from .qualified_return_cost_model import QUALIFIED_RETURN_COST_VERSION
            if (type(self.return_schema_version) is not int or self.return_schema_version != QUALIFIED_RETURN_COST_VERSION
                    or self.kind != 'return_one_to_owner_hand' or self.predicate is None
                    or self.card_type is not None or self.another):
                raise ValueError('New return-cost versions require an explicit subtype return choice')
        named_sacrifice = self.sacrifice_schema_version == NAMED_SACRIFICE_COST_VERSION
        if named_sacrifice != (self.sacrifice_name is not None) or named_sacrifice and self.another:
            raise ValueError("A named sacrifice choice requires a name and allows the ability source")
        if self.sacrifice_schema_version is not None:
            from .keyword_sacrifice_cost_model import KEYWORD_SACRIFICE_COST_VERSION
            if (type(self.sacrifice_schema_version) is not int or self.sacrifice_schema_version not in {
                        KEYWORD_SACRIFICE_COST_VERSION, NAMED_SACRIFICE_COST_VERSION, LAND_SUBTYPE_PAIR_VERSION, CHOSEN_TYPE_PRICE,
                    }
                    or self.kind!='sacrifice_one' or self.predicate is None or self.card_type is not None
                    or self.return_schema_version is not None or self.tap_schema_version is not None):
                raise ValueError('Qualified sacrifice choices require their explicit version and typed predicate')
            if self.sacrifice_schema_version == LAND_SUBTYPE_PAIR_VERSION:
                validate_land_subtype_pair_choice(self)
            if self.sacrifice_schema_version == CHOSEN_TYPE_PRICE:
                validate_chosen_type_price(self)
        if self.predicate_union is not None:
            from .sacrifice_union_model import (
                ANOTHER_CREATURE_ALTERNATIVE_VERSION, COLORED_OR_ARTIFACT_CREATURE_UNION_VERSION, SacrificePredicateUnion,
            )

            union = SacrificePredicateUnion.from_dict(self.predicate_union)
            if (union.schema_version not in (COLORED_OR_ARTIFACT_CREATURE_UNION_VERSION, ANOTHER_CREATURE_ALTERNATIVE_VERSION)
                    or union.schema_version == ANOTHER_CREATURE_ALTERNATIVE_VERSION and self.another
                    or self.kind != "sacrifice_one" or self.count != 1 or self.predicate is None
                    or any(value is not None for value in (self.tap_schema_version, self.return_schema_version,
                                                           self.sacrifice_schema_version))):
                raise ValueError("An activation sacrifice union requires its isolated typed creature cost")
            object.__setattr__(self, "predicate_union", FrozenMap(union.to_dict()))
        if self.count_parameter is not None:
            from .rules.announced_artifact_sacrifice_return import announced_artifact_predicate

            if (self.count_parameter != "x" or self.kind != "sacrifice_one" or self.count != 1
                    or self.zone != "battlefield" or self.card_type is not None or self.another
                    or thaw_value(self.predicate) != announced_artifact_predicate().to_dict()
                    or any(value is not None for value in (self.predicate_union, self.counter_amount,
                        self.tap_schema_version, self.return_schema_version, self.sacrifice_schema_version))):
                raise ValueError("An announced count requires its closed artifact sacrifice query")
        from .rules.linked_vehicle_token import COST_KIND as VEHICLE_COMPONENT_COST, validate_cost_choice

        if self.kind == VEHICLE_COMPONENT_COST:
            validate_cost_choice(self)
        from .rules.selected_untap_price import COST_KIND, validate_untap_choice
        if self.kind == COST_KIND:
            validate_untap_choice(self)
        if self.kind == "forage" and (
            self.count != 1 or self.zone != "battlefield" or self.card_type is not None or self.another
            or any(value is not None for value in (self.predicate, self.tap_schema_version,
                self.return_schema_version, self.sacrifice_schema_version, self.predicate_union))
        ):
            raise ValueError("Forage is one closed selected-cost choice")
        if self.kind == "sacrifice_up_to_three" and (
            self.count != 3 or self.zone != "battlefield" or self.card_type is not None or self.another
            or any(value is not None for value in (self.predicate, self.tap_schema_version,
                self.return_schema_version, self.sacrifice_schema_version, self.predicate_union))
        ):
            raise ValueError("Bounded sacrifice requires the closed up-to-three battlefield choice")
        from .rules.selected_counter_costs import SELECTED_COUNTER_COST_CAPABILITIES, validate_selected_counter_choice
        if self.kind in SELECTED_COUNTER_COST_CAPABILITIES:
            validate_selected_counter_choice(self)
        elif self.counter_amount is not None:
            raise ValueError("Counter amount requires a typed counter cost")
        if self.predicate is not None:
            if not isinstance(self.predicate, Mapping):
                raise ValueError("cost choice predicate must be an object")
            object.__setattr__(self, "predicate", FrozenMap(self.predicate))
            tap_cost = self.fixed_tap_cost()
            if tap_cost is None:
                thirteen_blood_tokens = (
                    self.kind == "sacrifice_one"
                    and self.count == 13
                    and self.zone == "battlefield"
                    and self.predicate.get("subtypes_all") in (("blood",), ["blood"])
                    and self.predicate.get("token") is True
                )
                if (self.count > 10 and not thirteen_blood_tokens) or self.card_type is not None:
                    raise ValueError(
                        "typed zone-change cost choices require one exact query and fixed count"
                    )
                cost = self.fixed_zone_change_cost()
                if cost is None or self.zone != cost.origin_zone:
                    raise ValueError(
                        "typed zone-change cost choice origin is inconsistent"
                    )
                if self.another and cost.operation not in ("sacrifice_one", "exile_one_from_graveyard"):
                    raise ValueError(
                        "another is supported only for typed sacrifice and graveyard exile costs"
                    )

    def fixed_zone_change_cost(self) -> Any | None:
        """Return the shared closed zone-change cost represented by this choice."""

        if self.predicate is None:
            return None
        from .additional_cost_vocabulary import (
            DISCARD_ONE_COST,
            FIXED_ZONE_CHANGE_COST_CONTRACTS,
            RETURN_ONE_TO_OWNER_HAND_COST,
            SACRIFICE_ONE_COST,
            ZONE_CHANGE_COST_KIND,
        )
        from .rules.casting_additional_costs import (
            FixedZoneChangeAdditionalCost,
        )

        from .combat_entry_activations import (
            FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND,
        )

        operation = (
            RETURN_ONE_TO_OWNER_HAND_COST
            if self.kind == FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND
            else self.kind
        )
        if self.kind == ANNOUNCED_SUBTYPE_SACRIFICE_KIND:
            operation = SACRIFICE_ONE_COST
        if self.kind == ANNOUNCED_HAND_DISCARD_KIND:
            operation = DISCARD_ONE_COST
        contract = FIXED_ZONE_CHANGE_COST_CONTRACTS.get(operation)
        if contract is None:
            return None
        version = self.sacrifice_schema_version or self.return_schema_version or 1
        if self.sacrifice_schema_version in {LAND_SUBTYPE_PAIR_VERSION, CHOSEN_TYPE_PRICE}:
            # The activation owner validates subtype requirements before the zone batch.
            # The zone batch moves the already selected lands through the normal cost owner.
            version = 1
        if self.kind == FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND:
            version = 2
        elif self.predicate_union is not None:
            version = 5
        descriptor = {
                "schema_version": version,
                "kind": ZONE_CHANGE_COST_KIND,
                "operation": operation,
                "count": 1 if self.kind in (ANNOUNCED_SUBTYPE_SACRIFICE_KIND, ANNOUNCED_HAND_DISCARD_KIND) else self.count,
                "choice_field": contract[2],
                "predicate": thaw_value(self.predicate),
            }
        if self.kind == FIXED_UNBLOCKED_ATTACKER_RETURN_COST_KIND:
            descriptor["unblocked_attacker"] = True
        if self.predicate_union is not None:
            descriptor["predicate_union"] = thaw_value(self.predicate_union)
        if self.sacrifice_name is not None:
            descriptor[NAMED_SACRIFICE_NAME_FIELD] = self.sacrifice_name
        return FixedZoneChangeAdditionalCost.from_descriptor(descriptor)

    def fixed_tap_cost(self) -> Any | None:
        """Return the shared closed selected-permanent tap cost, if present."""

        if self.predicate is None:
            return None
        from .rules.activation_costs import (
            FIXED_TAP_ACTIVATION_COST_KIND,
            FixedTapActivationCost,
        )

        if self.kind != FIXED_TAP_ACTIVATION_COST_KIND:
            return None
        return FixedTapActivationCost.from_descriptor(
            {
                "schema_version": self.tap_schema_version or (2 if self.predicate.get('colors_any') else 1),
                "kind": self.kind,
                "count": self.count,
                "zone": self.zone,
                "another": self.another,
                "predicate": thaw_value(self.predicate),
            }
        )

    def compact(self) -> dict[str, Any]:
        return _cost_choice_wire(self, compact=True)

    def to_dict(self) -> dict[str, Any]:
        return _cost_choice_wire(self, compact=False)

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "CostChoice":
        if not isinstance(value, Mapping) or set(value) not in _COST_CHOICE_SCHEMAS:
            raise ValueError("cost choices use a closed schema")
        if "counter_amount" in value and value["counter_amount"] is None:
            raise ValueError("Typed counter cost amounts must be nonnull")
        if "tap_schema_version" in value and value["tap_schema_version"] is None:
            raise ValueError("Explicit tap-cost versions must be nonnull")
        if 'return_schema_version' in value and value['return_schema_version'] is None:
            raise ValueError('Explicit return-cost versions must be nonnull')
        if 'sacrifice_schema_version' in value and value['sacrifice_schema_version'] is None:
            raise ValueError('Explicit sacrifice-cost versions must be nonnull')
        if "count_parameter" in value and value["count_parameter"] != "x":
            raise ValueError("An announced artifact quantity must be X")
        if NAMED_SACRIFICE_NAME_FIELD in value and value[NAMED_SACRIFICE_NAME_FIELD] is None:
            raise ValueError("An explicit sacrifice name must be nonnull")
        if "predicate_union" in value and value["predicate_union"] is None:
            raise ValueError("A sacrifice predicate union must be nonnull")
        if "predicate" in value and value["predicate"] is None:
            raise ValueError(
                "typed cost choice predicates must be nonnull objects"
            )
        return cls(
            kind=value["kind"],
            count=value["count"],
            zone=value["zone"],
            card_type=value["card_type"],
            another=value["another"],
            counter_amount=value.get("counter_amount"),
            tap_schema_version=value.get("tap_schema_version"),
            return_schema_version=value.get('return_schema_version'),
            sacrifice_schema_version=value.get('sacrifice_schema_version'),
            sacrifice_name=value.get(NAMED_SACRIFICE_NAME_FIELD),
            predicate_union=value.get("predicate_union"),
            count_parameter=value.get("count_parameter"),
            predicate=(
                FrozenMap(value["predicate"])
                if "predicate" in value
                else None
            ),
        )
