"""A separately versioned public quantity bound to one original player target."""
from collections.abc import Mapping
from dataclasses import dataclass
import re
from .object_predicate import ObjectQuerySpec
from .characteristic_fragments import CharacteristicQuantitySpec,CharacteristicQuantityScope,CharacteristicQuantityReduction
from .query_effect_amount_model import PublicQueryAmountSpec,PublicQueryAmountError

TARGET_PLAYER_QUERY_AMOUNT_KIND='target_player_public_query_amount'
TARGET_PLAYER_QUERY_AMOUNT_CAPABILITY='quantity_expression.target_player_public_query'
TARGET_PLAYER_QUERY_AMOUNT_MECHANIC='target-player-public-query-amount'


SCOPED_TARGET_PLAYER_QUERY_VERSION = 2


@dataclass(frozen=True,slots=True)
class TargetPlayerQueryAmountSpec:
    amount: PublicQueryAmountSpec
    target_index: int | None = 0
    schema_version: int = 1
    target_ref: str | None = None

    def __post_init__(self):
        if type(self.schema_version) is not int or not isinstance(self.amount, PublicQueryAmountSpec):
            raise PublicQueryAmountError("Target public amount requires its explicit version and one player target")
        if self.schema_version == 3:
            if (type(self.target_index) is not int or self.target_index != 0 or self.target_ref is not None
                    or self.amount != graveyard_creature_count()):
                raise PublicQueryAmountError("Expected the original target's graveyard creature count")
            return
        if self.schema_version == 1:
            if type(self.target_index) is not int or self.target_index != 0 or self.target_ref is not None:
                raise PublicQueryAmountError("Target public amount requires its original first player target")
        elif self.schema_version == SCOPED_TARGET_PLAYER_QUERY_VERSION:
            if (self.target_index is not None or type(self.target_ref) is not str
                    or not re.fullmatch(r"\$target\.(?:0|[1-9][0-9]*)", self.target_ref)):
                raise PublicQueryAmountError("Scoped target public amount requires one explicit player target reference")
        else:
            raise PublicQueryAmountError("Target public amount version is unsupported")
        quantity=self.amount.quantity
        if (self.amount.schema_version!=1 or self.amount.binding_id is not None or self.amount.coefficient<=0
                or not isinstance(quantity,CharacteristicQuantitySpec)
                or quantity.scope is not CharacteristicQuantityScope.CONTROLLER_ZONE
                or quantity.query is None or quantity.query.zones!=('battlefield',)
                or quantity.exclude_source or quantity.exclude_attached_object
                or quantity.multiplier!=1 or quantity.offset!=0
                or quantity.reduction not in {CharacteristicQuantityReduction.OBJECT_COUNT,
                    CharacteristicQuantityReduction.DISTINCT_BASIC_LAND_TYPES}):
            raise PublicQueryAmountError('Target public amount accepts an independent positive public battlefield count')

    def to_dict(self):
        subject = ({"target_ref": self.target_ref} if self.schema_version == SCOPED_TARGET_PLAYER_QUERY_VERSION
                   else {"target_index": self.target_index})
        return {"kind": TARGET_PLAYER_QUERY_AMOUNT_KIND, "schema_version": self.schema_version,
                **subject, "amount": self.amount.to_dict()}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or value.get("kind") != TARGET_PLAYER_QUERY_AMOUNT_KIND:
            raise PublicQueryAmountError("Target public amount fields are closed")
        version = value.get("schema_version")
        subject = "target_ref" if version == SCOPED_TARGET_PLAYER_QUERY_VERSION else "target_index"
        if set(value) != {"kind", "schema_version", "amount", subject}:
            raise PublicQueryAmountError("Target public amount fields are closed")
        return cls(PublicQueryAmountSpec.from_dict(value["amount"]), value.get("target_index"), version,
                   value.get("target_ref"))


def graveyard_creature_count():
    query = ObjectQuerySpec(zones=("graveyard",), types_all=("creature",))
    return PublicQueryAmountSpec(CharacteristicQuantitySpec(
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query))


def target_player_creature_count_amount():
    query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
    count = CharacteristicQuantitySpec(scope=CharacteristicQuantityScope.CONTROLLER_ZONE, query=query)
    return TargetPlayerQueryAmountSpec(
        PublicQueryAmountSpec(count), target_index=None,
        schema_version=SCOPED_TARGET_PLAYER_QUERY_VERSION, target_ref="$target.0",
    )
