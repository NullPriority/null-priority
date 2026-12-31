from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Mapping, TypeAlias

if TYPE_CHECKING:
    from .model import EntryReplacementScope

from .immutable import FrozenMap, freeze_value, thaw_value
from ..entry_designations import ENTRY_CARD_NAME_OPERATION, EntryCardNameChoice
from .amplify import AmplifyEntryOperation
from .counted_entry_counters import (
    CHOSEN_ENTRY_COUNTER_TRANSFER_OPERATION, ENTRY_COUNTER_TRANSFER_OPERATION,
    ChosenTransferEntryCounters, CreateCountedEntryCounters, TransferEntryCounters,
)
from .tribute import OpenTributeEntryChoice,CompleteTributeEntryChoice
from ..devour import DevourSpec,DevourObject,DevourProposal
from ..self_graveyard_exile_model import SELF_GRAVEYARD_SHUFFLE_OPERATION, RevealForOwnerLibraryShuffle
from ..rules.linked_graveyard_entry import LINKED_GRAVEYARD_ENTRY_OPERATION, LinkedGraveyardEntryOperation
from ..rules.token_definition_alternatives import ChooseReplacementTokenDefinition, OPERATION as OPTIONAL_TOKEN_DEFINITION


OPERATION_SCHEMA_VERSION = 1
_DREDGE_LABEL = "Dredge "


class ReplacementOperationError(ValueError):
    pass


def _exact_fields(
    value: Mapping[str, Any], expected: set[str], *, operation: str
) -> None:
    actual = set(value)
    if actual != expected:
        missing = sorted(expected - actual)
        unknown = sorted(actual - expected)
        details: list[str] = []
        if missing:
            details.append("missing " + ", ".join(missing))
        if unknown:
            details.append("unknown " + ", ".join(unknown))
        raise ReplacementOperationError(
            f"Replacement {operation} fields: {'; '.join(details)}"
        )


def _field(value: Any, *, operation: str) -> str:
    result = str(value or "")
    if not result:
        raise ReplacementOperationError(
            f"Replacement {operation} requires a field"
        )
    return result


def _integer(value: Any, *, field: str, minimum: int | None = None) -> int:
    if type(value) is not int or (minimum is not None and value < minimum):
        qualifier = f" at least {minimum}" if minimum is not None else ""
        raise ReplacementOperationError(
            f"Replacement {field} must be an integer{qualifier}"
        )
    return value


def entry_object_references(value: object, *, wire: bool = False) -> tuple[str, ...]:
    """Only JSON arrays cross the wire. Internal replay also accepts tuples."""
    from .model import ReplacementEffectError

    if (not isinstance(value, list if wire else (list, tuple))
            or any(type(ref) is not str or not ref for ref in value)
            or len(set(value)) != len(value)):
        raise ReplacementEffectError(
            "Replacement object selections must be distinct nonempty references"
        )
    return tuple(value)


@dataclass(frozen=True,slots=True)
class DevourEntryOperation:
    controller: str
    component_id: str
    spec: DevourSpec
    candidates: tuple[DevourObject,...]
    schema_version: int=OPERATION_SCHEMA_VERSION

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version!=1:raise ReplacementOperationError('Unsupported Devour entry operation version')
        DevourProposal(self.controller,self.component_id,self.spec,self.candidates)

    def eligible_cards(
        self, scope: EntryReplacementScope | None, entrant_id: str | None
    ) -> tuple[DevourObject, ...]:
        """Use the same simultaneous boundary for the offer and the sacrifice."""
        from .model import ReplacementEffectError

        if scope is None or entrant_id not in scope.entering_objects:
            raise ReplacementEffectError(
                "Devour requires a scope containing the entering object"
            )
        eligible = set(scope.eligible_zone_choices(
            card.object_id for card in self.candidates
        ))
        return tuple(card for card in self.candidates if card.object_id in eligible)

    def to_dict(self):return {'op':'prepare_devour_entry','controller':self.controller,'component_id':self.component_id,
        'spec':self.spec.to_dict(),'candidates':[c.to_dict() for c in self.candidates]}

    @classmethod
    def from_dict(cls,value):
        _exact_fields(value,{'op','controller','component_id','spec','candidates'},operation='prepare_devour_entry')
        if not isinstance(value['candidates'],(list,tuple)):raise ReplacementOperationError('Devour candidate identities must be an array')
        return cls(value['controller'],value['component_id'],DevourSpec.from_dict(value['spec']),tuple(DevourObject.from_dict(v) for v in value['candidates']))


@dataclass(frozen=True, slots=True)
class GraveyardCopyEntryOperation:
    controller: str
    component_id: str
    candidates: tuple[Any, ...]

    def __post_init__(self) -> None:
        from ..rules.graveyard_entry_copy import GraveyardCopyCard

        if (any(type(value) is not str or not value for value in (self.controller,self.component_id))
                or type(self.candidates) is not tuple
                or any(not isinstance(card,GraveyardCopyCard) for card in self.candidates)
                or any(len({getattr(card, key) for card in self.candidates}) != len(self.candidates)
                       for key in ("object_id","incarnation","ref"))):
            raise ReplacementOperationError("A graveyard copy proposal needs unique captured public cards")

    def eligible_cards(self,event):
        scope=event.entry_scope
        if scope is None:
            return ()
        allowed=set(scope.eligible_zone_choices(card.object_id for card in self.candidates))
        return tuple(card for card in self.candidates if card.object_id in allowed)

    def to_dict(self) -> dict[str, Any]:
        return {"op":"prepare_graveyard_copy_pair","schema_version":1,"controller":self.controller,
                "component_id":self.component_id,"candidates":[card.to_dict() for card in self.candidates]}

    @classmethod
    def from_dict(cls,value: Mapping[str, Any]) -> "GraveyardCopyEntryOperation":
        from ..rules.graveyard_entry_copy import GraveyardCopyCard

        _exact_fields(value,{"op","schema_version","controller","component_id","candidates"},
                      operation="prepare_graveyard_copy_pair")
        if (type(value["schema_version"]) is not int or value["schema_version"]!=1
                or not isinstance(value["candidates"],(list,tuple))):
            raise ReplacementOperationError("Graveyard copy candidates require their closed version-one array")
        return cls(value["controller"],value["component_id"],tuple(GraveyardCopyCard.from_dict(v) for v in value["candidates"]))


ENTRY_OBJECT_SELECTION_OPERATIONS = (
    DevourEntryOperation, AmplifyEntryOperation, GraveyardCopyEntryOperation, LinkedGraveyardEntryOperation,
    ChosenTransferEntryCounters,
)


@dataclass(frozen=True, slots=True)
class SetField:
    field: str
    value: Any
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        object.__setattr__(self, "field", _field(self.field, operation="set"))
        object.__setattr__(self, "value", freeze_value(self.value))

    def to_dict(self) -> dict[str, Any]:
        return {"op": "set", "field": self.field, "value": thaw_value(self.value)}


@dataclass(frozen=True, slots=True)
class AddAmount:
    field: str
    amount: int
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        object.__setattr__(self, "field", _field(self.field, operation="add"))
        _integer(self.amount, field="add amount")

    def to_dict(self) -> dict[str, Any]:
        return {"op": "add", "field": self.field, "amount": self.amount}


@dataclass(frozen=True, slots=True)
class MultiplyAmount:
    field: str
    factor: int
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "field", _field(self.field, operation="multiply")
        )
        _integer(self.factor, field="multiply factor", minimum=0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "multiply",
            "field": self.field,
            "factor": self.factor,
        }


def amount_modifier_operations(
    multiplier: int, additional: int,
) -> tuple[MultiplyAmount | AddAmount, ...]:
    """Build amount replacement operations in their execution order."""
    operations: list[MultiplyAmount | AddAmount] = []
    if multiplier != 1:
        operations.append(MultiplyAmount("amount", multiplier))
    if additional:
        operations.append(AddAmount("amount", additional))
    return tuple(operations)


@dataclass(frozen=True, slots=True)
class HalveCounterPlacementAmount:
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != OPERATION_SCHEMA_VERSION:
            raise ReplacementOperationError("Counter placement halving requires the supported operation version")

    def to_dict(self) -> dict[str, Any]:
        return {"op": "halve_counter_placement_amount"}


TRACK_UNPREVENTABLE_AMOUNT_VERSION = 5
HALF_ROUNDED_UP_PREVENTION_VERSION = 6
SOURCE_INCARNATION_COUNTER_PREVENTION_VERSION = 8
TWICE_DAMAGE_MILL_VERSION = 9
OPPONENTS_DAMAGE_MILL_VERSION = 10
UNPREVENTABLE_DAMAGE_ATTEMPTS = "unpreventable_damage_attempts"
COMBAT_DAMAGE_COUNTERS_MILL_APPLIED = "combat_damage_counters_mill_applied"
COMBAT_DAMAGE_COUNTERS_MILL_OPERATION = "replace_combat_damage_with_counters_mill"
COUNTER_AFTERMATH_PREVENTION_VERSION = 7


@dataclass(frozen=True, slots=True)
class ReplaceCombatDamageWithCountersMill:
    """CR 614.1a: replace combat damage from this source to a player with +1/+1 counters and mill.

    Unlike PreventAmount, this is a non-prevention replacement effect: it applies
    even when damage can't be prevented (CR 120.7, 615.12) and never increments
    ``prevented``.
    """

    source_ref: str
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != OPERATION_SCHEMA_VERSION:
            raise ReplacementOperationError(
                "Combat damage counters/mill replacement requires the supported operation version"
            )
        if type(self.source_ref) is not str or not self.source_ref or self.source_ref != self.source_ref.strip():
            raise ReplacementOperationError(
                "Combat damage counters/mill replacement requires a nonempty source ref"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": COMBAT_DAMAGE_COUNTERS_MILL_OPERATION,
            "source_ref": self.source_ref,
        }


@dataclass(frozen=True, slots=True)
class StaticPreventionCounterSource:
    ref: str
    object_id: str
    logical_object_id: str
    controller: str

    def __post_init__(self) -> None:
        if (any(type(value) is not str or not value for value in (
                self.ref, self.object_id, self.logical_object_id, self.controller))
                or not self.logical_object_id.startswith(f"{self.object_id}@")):
            raise ReplacementOperationError("Static prevention counters require the original source incarnation")

    def to_dict(self) -> dict[str, str]:
        return {"ref": self.ref, "object_id": self.object_id,
                "logical_object_id": self.logical_object_id, "controller": self.controller}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "StaticPreventionCounterSource":
        if not isinstance(value, Mapping):
            raise ReplacementOperationError("Static prevention counter source must be an object")
        _exact_fields(value, {"ref", "object_id", "logical_object_id", "controller"}, operation="prevent counter source")
        return cls(**value)


@dataclass(frozen=True, slots=True)
class PreventAmount:
    amount: int | None = None
    schema_version: int = OPERATION_SCHEMA_VERSION
    damage_remaining: int | None = None
    life_gain_player: str | None = None
    draw_for_combat_players: bool = False
    counter_placing_player: str | None = None
    source_incarnation_counter: StaticPreventionCounterSource | None = None
    mill_player: str | None = None
    mill_opponents_of: str | None = None

    def __post_init__(self) -> None:
        if self.mill_opponents_of is not None or self.schema_version == OPPONENTS_DAMAGE_MILL_VERSION:
            player = self.mill_opponents_of
            if (type(self.schema_version) is not int or self.schema_version != OPPONENTS_DAMAGE_MILL_VERSION
                    or type(player) is not str or not player or player.startswith("$") or player != player.strip()
                    or self.amount is not None or self.damage_remaining is not None or self.life_gain_player is not None
                    or self.source_incarnation_counter is not None or self.counter_placing_player is not None
                    or self.mill_player is not None or self.draw_for_combat_players is not False):
                raise ReplacementOperationError("Opponents prevention mill requires complete prevention and one controller")
            return
        if self.mill_player is not None or self.schema_version == TWICE_DAMAGE_MILL_VERSION:
            player = self.mill_player
            if (type(self.schema_version) is not int or self.schema_version != TWICE_DAMAGE_MILL_VERSION
                    or type(player) is not str or not player or player.startswith("$") or player != player.strip()
                    or self.amount is not None or self.damage_remaining is not None or self.life_gain_player is not None
                    or self.source_incarnation_counter is not None or self.counter_placing_player is not None
                    or self.draw_for_combat_players is not False):
                raise ReplacementOperationError("Prevention mill requires complete prevention and one player")
            return
        if self.counter_placing_player is not None or self.schema_version == COUNTER_AFTERMATH_PREVENTION_VERSION:
            player = self.counter_placing_player
            if (type(self.schema_version) is not int or self.schema_version != COUNTER_AFTERMATH_PREVENTION_VERSION
                    or type(player) is not str or not player or player.startswith("$") or player != player.strip()
                    or self.amount is not None or self.damage_remaining is not None or self.life_gain_player is not None
                    or self.source_incarnation_counter is not None
                    or self.draw_for_combat_players is not False):
                raise ReplacementOperationError("Prevention counter placement requires its own complete prevention version")
            return
        if type(self.draw_for_combat_players) is not bool:
            raise ReplacementOperationError("Combat prevention draws require a Boolean marker")
        if self.source_incarnation_counter is not None or self.schema_version == SOURCE_INCARNATION_COUNTER_PREVENTION_VERSION:
            if (type(self.schema_version) is not int
                    or self.schema_version != SOURCE_INCARNATION_COUNTER_PREVENTION_VERSION
                    or not isinstance(self.source_incarnation_counter, StaticPreventionCounterSource)
                    or self.draw_for_combat_players or self.amount is not None
                    or self.damage_remaining is not None or self.life_gain_player is not None):
                raise ReplacementOperationError("Static source counters require complete prevention and their exact version")
            return
        if self.schema_version == TRACK_UNPREVENTABLE_AMOUNT_VERSION:
            if (type(self.schema_version) is not int or self.draw_for_combat_players
                    or self.amount is not None or self.damage_remaining is not None or self.life_gain_player is not None):
                raise ReplacementOperationError("Unpreventable tracking requires complete prevention and its own version")
        elif self.schema_version == HALF_ROUNDED_UP_PREVENTION_VERSION:
            if (type(self.schema_version) is not int or self.draw_for_combat_players
                    or self.amount is not None or self.damage_remaining is not None or self.life_gain_player is not None):
                raise ReplacementOperationError("Rounded-up half prevention requires its own version with no other result")
        elif self.draw_for_combat_players or self.schema_version == 4:
            if (type(self.schema_version) is not int or self.schema_version != 4 or not self.draw_for_combat_players
                    or self.amount is not None or self.damage_remaining is not None or self.life_gain_player is not None):
                raise ReplacementOperationError("Combat prevention draws require complete prevention and their exact version")
        elif self.life_gain_player is not None or self.schema_version == 3:
            if (
                type(self.schema_version) is not int or self.schema_version != 3
                or type(self.life_gain_player) is not str or not self.life_gain_player
                or self.life_gain_player.startswith("$") or self.life_gain_player != self.life_gain_player.strip()
                or self.amount is not None or self.damage_remaining is not None
            ):
                raise ReplacementOperationError("Prevention life gain requires one player and complete prevention")
        elif self.damage_remaining is not None:
            if (self.amount is not None or type(self.schema_version) is not int or self.schema_version != 2
                    or type(self.damage_remaining) is not int or self.damage_remaining != 1):
                raise ReplacementOperationError("Fixed-remainder prevention requires its version and a remainder of one")
        elif type(self.schema_version) is not int or self.schema_version != OPERATION_SCHEMA_VERSION:
            raise ReplacementOperationError("Ordinary prevention requires the supported operation version")
        elif self.amount is not None:
            _integer(self.amount, field="prevent amount", minimum=0)

    def requested_prevention(self, available: int) -> int:
        if self.schema_version == HALF_ROUNDED_UP_PREVENTION_VERSION:
            return (available + 1) // 2
        if self.damage_remaining is not None:
            return max(0, available - self.damage_remaining)
        return available if self.amount is None else self.amount

    @property
    def tracks_unpreventable_amount(self) -> bool:
        return self.schema_version in (TRACK_UNPREVENTABLE_AMOUNT_VERSION, SOURCE_INCARNATION_COUNTER_PREVENTION_VERSION,
                                        TWICE_DAMAGE_MILL_VERSION, OPPONENTS_DAMAGE_MILL_VERSION)

    def to_dict(self) -> dict[str, Any]:
        if self.mill_opponents_of is not None:
            return {"op": "prevent", "schema_version": self.schema_version, "mill_opponents_of": self.mill_opponents_of}
        if self.mill_player is not None:
            return {"op": "prevent", "schema_version": self.schema_version, "mill_player": self.mill_player}
        if self.source_incarnation_counter is not None:
            return {"op": "prevent", "schema_version": self.schema_version,
                    "source_incarnation_counter": self.source_incarnation_counter.to_dict()}
        if self.tracks_unpreventable_amount:
            return {"op": "prevent", "schema_version": TRACK_UNPREVENTABLE_AMOUNT_VERSION}
        if self.schema_version == HALF_ROUNDED_UP_PREVENTION_VERSION:
            return {"op": "prevent", "schema_version": HALF_ROUNDED_UP_PREVENTION_VERSION}
        if self.draw_for_combat_players:
            return {"op": "prevent", "schema_version": 4, "draw_for_combat_players": True}
        if self.life_gain_player is not None:
            return {"op": "prevent", "schema_version": self.schema_version, "life_gain_player": self.life_gain_player}
        if self.damage_remaining is not None:
            return {"op": "prevent", "schema_version": self.schema_version, "damage_remaining": self.damage_remaining}
        if self.counter_placing_player is not None:
            return {"op": "prevent", "schema_version": self.schema_version, "counter_placing_player": self.counter_placing_player}
        return {
            "op": "prevent",
            **({"amount": self.amount} if self.amount is not None else {}),
        }


@dataclass(frozen=True, slots=True)
class PreventUsingShield:
    """Consume a durable prevention resource at a batch boundary.

    The operation deliberately contains no mutable state. ``remaining`` is a
    replay-pinned snapshot used to validate the eventual commit plan; the
    authoritative shield is changed only after the complete damage batch has
    validated.
    """

    shield_id: str
    remaining: int | None
    consume_on_application: bool = True
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        shield_id = str(self.shield_id or "")
        if not shield_id:
            raise ReplacementOperationError(
                "Shield prevention requires a stable shield ID"
            )
        if self.remaining is not None:
            _integer(
                self.remaining,
                field="shield remaining amount",
                minimum=1,
            )
        if type(self.consume_on_application) is not bool:
            raise ReplacementOperationError(
                "Shield consumption policy must be a boolean"
            )
        object.__setattr__(self, "shield_id", shield_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "prevent_using_shield",
            "shield_id": self.shield_id,
            "remaining": self.remaining,
            "consume_on_application": self.consume_on_application,
        }


@dataclass(frozen=True, slots=True)
class RedirectDamage:
    """Replace one damage recipient with a complete public snapshot."""

    target: str
    target_kind: str
    target_controller: str
    target_object_id: str | None = None
    target_logical_object_id: str | None = None
    target_owner: str | None = None
    target_types: tuple[str, ...] = ()
    target_subtypes: tuple[str, ...] = ()
    schema_version: int = OPERATION_SCHEMA_VERSION
    target_scope_facts: tuple[str,...] = ()
    target_combat_partners: tuple[str,...] = ()
    target_colors: tuple[str,...] = ()
    target_supertypes: tuple[str,...] = ()
    maximum_damage: int | None = None

    def __post_init__(self) -> None:
        from ..damage_scope_facts import canonical_damage_scope_facts,canonical_damage_partner_identities
        object.__setattr__(self,'target_scope_facts',canonical_damage_scope_facts(self.target_scope_facts))
        object.__setattr__(self,'target_combat_partners',canonical_damage_partner_identities(self.target_combat_partners))
        if not isinstance(self.target_colors,(list,tuple)) or any(type(c) is not str or c not in 'WUBRG' for c in self.target_colors):
            raise ReplacementOperationError('Damage redirection target colors are malformed')
        if not isinstance(self.target_supertypes,(list,tuple)) or any(type(s) is not str or not s for s in self.target_supertypes):
            raise ReplacementOperationError('Damage redirection target supertypes are malformed')
        object.__setattr__(self,'target_colors',tuple(sorted(set(self.target_colors))))
        object.__setattr__(self,'target_supertypes',tuple(sorted(set(self.target_supertypes))))
        target = str(self.target or "")
        target_kind = str(self.target_kind or "")
        controller = str(self.target_controller or "")
        if not target or not controller or target_kind not in {
            "player",
            "permanent",
        }:
            raise ReplacementOperationError(
                "Damage redirection requires a player or permanent snapshot"
            )
        if self.maximum_damage is not None and (
            type(self.maximum_damage) is not int or self.maximum_damage <= 0
            or (self.maximum_damage != 1 and target_kind != "permanent")
        ):
            raise ReplacementOperationError("Finite redirection requires positive damage and a permanent recipient")
        object_id = str(self.target_object_id or "") or None
        logical_id = str(self.target_logical_object_id or "") or None
        owner = str(self.target_owner or "") or None
        if target_kind == "player":
            if any(value is not None for value in (object_id, logical_id, owner)):
                raise ReplacementOperationError(
                    "A redirected player cannot carry object identity"
                )
        elif not all((object_id, logical_id, owner)):
            raise ReplacementOperationError(
                "A redirected permanent requires complete object identity"
            )
        types = tuple(sorted({str(value) for value in self.target_types if str(value)}))
        subtypes = tuple(
            sorted({str(value) for value in self.target_subtypes if str(value)})
        )
        object.__setattr__(self, "target", target)
        object.__setattr__(self, "target_kind", target_kind)
        object.__setattr__(self, "target_controller", controller)
        object.__setattr__(self, "target_object_id", object_id)
        object.__setattr__(self, "target_logical_object_id", logical_id)
        object.__setattr__(self, "target_owner", owner)
        object.__setattr__(self, "target_types", types)
        object.__setattr__(self, "target_subtypes", subtypes)

    def to_dict(self) -> dict[str, Any]:
        return {
            **({"maximum_damage" if self.maximum_damage == 1 else "maximum_damage_v2": self.maximum_damage}
               if self.maximum_damage is not None else {}),
            **({'target_scope_facts':list(self.target_scope_facts)} if self.target_scope_facts else {}),
            **({'target_combat_partners':list(self.target_combat_partners)} if self.target_combat_partners else {}),
            **({'target_colors':list(self.target_colors)} if self.target_colors else {}),
            **({'target_supertypes':list(self.target_supertypes)} if self.target_supertypes else {}),
            "op": "redirect_damage",
            "target": self.target,
            "target_kind": self.target_kind,
            "target_controller": self.target_controller,
            "target_object_id": self.target_object_id,
            "target_logical_object_id": self.target_logical_object_id,
            "target_owner": self.target_owner,
            "target_types": list(self.target_types),
            "target_subtypes": list(self.target_subtypes),
        }


@dataclass(frozen=True, slots=True)
class AppendValues:
    field: str
    values: tuple[Any, ...]
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "field", _field(self.field, operation="append")
        )
        if not isinstance(self.values, (list, tuple)):
            raise ReplacementOperationError(
                "Replacement append values must be an array"
            )
        object.__setattr__(
            self,
            "values",
            tuple(freeze_value(value) for value in self.values),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "append",
            "field": self.field,
            "values": [thaw_value(value) for value in self.values],
        }


@dataclass(frozen=True, slots=True)
class UnionValues:
    field: str
    values: tuple[Any, ...]
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "field", _field(self.field, operation="union")
        )
        if not isinstance(self.values, (list, tuple)):
            raise ReplacementOperationError(
                "Replacement union values must be an array"
            )
        object.__setattr__(
            self,
            "values",
            tuple(freeze_value(value) for value in self.values),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "union",
            "field": self.field,
            "values": [thaw_value(value) for value in self.values],
        }


@dataclass(frozen=True, slots=True)
class CreateNestedEvent:
    event: FrozenMap
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if not isinstance(self.event, Mapping):
            raise ReplacementOperationError(
                "Nested replacement operation requires an event object"
            )
        object.__setattr__(self, "event", FrozenMap(self.event))

    def to_dict(self) -> dict[str, Any]:
        return {"op": "nested_event", "event": thaw_value(self.event)}


@dataclass(frozen=True, slots=True)
class CreateAffectedObjectCounter:
    """Create a counter-placement child for a zone event's affected object.

    Unlike ``CreateNestedEvent``, this operation carries no object-specific
    state.  One immutable replacement effect can therefore participate in a
    simultaneous batch without being duplicated or rebound per object.
    """

    counter_name: str
    amount: int
    placing_player: str
    source_ref: str
    sequence: int = 0
    schema_version: int = OPERATION_SCHEMA_VERSION
    exile_only: bool = False

    def __post_init__(self) -> None:
        if type(self.counter_name) is not str:
            raise ReplacementOperationError(
                "Affected-object counter name must be a string"
            )
        normalized = " ".join(self.counter_name.casefold().split())
        if not normalized:
            raise ReplacementOperationError(
                "Affected-object counters require a counter name"
            )
        object.__setattr__(self, "counter_name", normalized)
        _integer(self.amount, field="affected-object counter amount", minimum=1)
        for field_name in ("placing_player", "source_ref"):
            value = getattr(self, field_name)
            if type(value) is not str or not value:
                raise ReplacementOperationError(
                    f"Affected-object counters require string {field_name}"
                )
        _integer(self.sequence, field="affected-object counter sequence", minimum=0)
        if type(self.exile_only) is not bool or self.exile_only and (normalized != "silver" or self.amount != 1):
            raise ReplacementOperationError("An exile-only placement requires one silver counter")

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "create_affected_object_counter",
            "counter_name": self.counter_name,
            "amount": self.amount,
            "placing_player": self.placing_player,
            "source_ref": self.source_ref,
            "sequence": self.sequence,
            **({"exile_only": True} if self.exile_only else {}),
        }


@dataclass(frozen=True, slots=True)
class AddAffectedObjectCounter(CreateAffectedObjectCounter):
    """Add counters to the affected entry's current counter instruction."""

    def to_dict(self) -> dict[str, Any]:
        return {**CreateAffectedObjectCounter.to_dict(self), "op": "add_affected_object_counter"}


@dataclass(frozen=True, slots=True)
class GrantAffectedObjectSubtype:
    subtype: str
    sequence: int = 0
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        from ..creature_subtypes import canonical_creature_subtype
        if type(self.subtype) is not str or canonical_creature_subtype(self.subtype) != self.subtype:
            raise ReplacementOperationError("Entry subtype grants require a canonical creature subtype")
        _integer(self.sequence, field="entry subtype sequence", minimum=0)
        if type(self.schema_version) is not int or self.schema_version != OPERATION_SCHEMA_VERSION:
            raise ReplacementOperationError("Unsupported entry subtype operation version")

    def to_dict(self) -> dict[str, Any]:
        return {"op": "grant_affected_object_subtype", "subtype": self.subtype, "sequence": self.sequence}


@dataclass(frozen=True, slots=True)
class GrantAffectedObjectKeyword:
    """Grant one closed keyword to the affected entering zone object."""

    keyword: str
    sequence: int = 0
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.keyword) is not str:
            raise ReplacementOperationError(
                "Affected-object keyword must be a string"
            )
        keyword = " ".join(self.keyword.casefold().split())
        if keyword not in {
            "flying",
            "first strike",
            "haste",
            "trample",
            "vigilance",
        }:
            raise ReplacementOperationError(
                "Affected-object keyword is outside the represented vocabulary"
            )
        object.__setattr__(self, "keyword", keyword)
        _integer(
            self.sequence,
            field="affected-object keyword sequence",
            minimum=0,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "grant_affected_object_keyword",
            "keyword": self.keyword,
            "sequence": self.sequence,
        }


MATCH_PENDING_TOKEN_QUANTITY = "match_pending_creation"
MATCH_PENDING_ADDITIONAL_TOKEN_HANDLER_ID = "replacement.token.additional.v3"


@dataclass(frozen=True, slots=True)
class CreateAdditionalToken:
    """Add a fixed or event-matching token specification to a creation event.

    The operation is an immutable replacement-event transformation.  It does
    not create a permanent or inspect mutable game state; the authoritative
    token-creation owner commits the transformed specification only after the
    complete replacement batch has resolved.
    """

    name: str
    quantity: int | str
    characteristics: FrozenMap
    card_types: tuple[str, ...]
    subtypes: tuple[str, ...]
    handler_id: str
    source_ref: str
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        for field_name in ("name", "handler_id", "source_ref"):
            value = getattr(self, field_name)
            if type(value) is not str or not value.strip():
                raise ReplacementOperationError(
                    f"Additional tokens require nonempty {field_name}"
                )
            object.__setattr__(self, field_name, value.strip())
        matching = type(self.quantity) is str and self.quantity == MATCH_PENDING_TOKEN_QUANTITY
        if matching != (self.handler_id == MATCH_PENDING_ADDITIONAL_TOKEN_HANDLER_ID):
            raise ReplacementOperationError("Only the counted additional-token handler matches pending creation")
        if not matching:
            _integer(self.quantity, field="additional token quantity", minimum=1)
        if not isinstance(self.characteristics, Mapping):
            raise ReplacementOperationError(
                "Additional token characteristics must be an object"
            )
        object.__setattr__(
            self,
            "characteristics",
            FrozenMap(self.characteristics),
        )
        for field_name in ("card_types", "subtypes"):
            supplied = getattr(self, field_name)
            if not isinstance(supplied, (list, tuple)) or any(
                type(value) is not str or not value.strip()
                for value in supplied
            ):
                raise ReplacementOperationError(
                    f"Additional token {field_name} must be nonempty strings"
                )
            normalized = tuple(
                sorted({value.casefold().strip() for value in supplied})
            )
            object.__setattr__(self, field_name, normalized)
        if not self.card_types:
            raise ReplacementOperationError(
                "Additional tokens require at least one card type"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "create_additional_token",
            "name": self.name,
            "quantity": self.quantity,
            "characteristics": thaw_value(self.characteristics),
            "card_types": list(self.card_types),
            "subtypes": list(self.subtypes),
            "handler_id": self.handler_id,
            "source_ref": self.source_ref,
        }


@dataclass(frozen=True, slots=True)
class MultiplyTokenCreation:
    """Copy every current token specification within one creation event.

    The immutable specifications, including any association used to choose an
    attacking destination, are copied before the authoritative token owner
    allocates identities or commits permanents.
    """

    factor: int
    handler_id: str
    source_ref: str
    schema_version: int = OPERATION_SCHEMA_VERSION

    creature_only: bool = False

    def __post_init__(self) -> None:
        _integer(self.factor, field="token multiplier factor", minimum=2)
        if type(self.creature_only) is not bool:
            raise ReplacementOperationError("The optional creature-token scope must be a boolean")
        for field_name in ("handler_id", "source_ref"):
            value = getattr(self, field_name)
            if type(value) is not str or not value.strip():
                raise ReplacementOperationError(
                    f"Token multiplication requires nonempty {field_name}"
                )
            object.__setattr__(self, field_name, value.strip())

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "multiply_token_creation",
            "factor": self.factor,
            "handler_id": self.handler_id,
            "source_ref": self.source_ref,
            **({"creature_only": True} if self.creature_only else {}),
        }


@dataclass(frozen=True, slots=True)
class ReplaceCreatureTokenDefinition:
    """Substitute the definition of each current creature member of a creation."""

    name: str
    characteristics: FrozenMap
    handler_id: str
    source_ref: str
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        for field_name in ("name", "handler_id", "source_ref"):
            value = getattr(self, field_name)
            if type(value) is not str or not value.strip():
                raise ReplacementOperationError("Token definition replacement requires nonempty identity fields")
        if not isinstance(self.characteristics, Mapping):
            raise ReplacementOperationError("Token definition replacement requires characteristic data")
        characteristics = FrozenMap(self.characteristics)
        if type(characteristics.get("type_line")) is not str:
            raise ReplacementOperationError("Token definition replacement requires a replacement type line")
        object.__setattr__(self, "characteristics", characteristics)

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "replace_creature_token_definition",
            "name": self.name,
            "characteristics": thaw_value(self.characteristics),
            "handler_id": self.handler_id,
            "source_ref": self.source_ref,
        }


@dataclass(frozen=True, slots=True)
class ReplacePredefinedArtifactTokenSet:
    """Replace each matching definition with the fixed predefined artifact set."""

    handler_id: str
    source_ref: str
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if any(type(value) is not str or not value.strip()
               for value in (self.handler_id, self.source_ref)):
            raise ReplacementOperationError("Predefined token substitution requires component and source IDs")

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "replace_predefined_artifact_token_set",
            "handler_id": self.handler_id,
            "source_ref": self.source_ref,
        }


@dataclass(frozen=True, slots=True)
class ReserveZoneChange:
    objects: tuple[str, ...] = ()
    from_field: str | None = None
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        values = tuple(str(value) for value in self.objects)
        if any(not value for value in values):
            raise ReplacementOperationError(
                "Zone-change reservation requires stable object IDs"
            )
        field = str(self.from_field or "") or None
        if bool(values) == bool(field):
            raise ReplacementOperationError(
                "Zone-change reservation requires exactly one object source"
            )
        object.__setattr__(self, "objects", values)
        object.__setattr__(self, "from_field", field)

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "reserve_zone_change",
            **(
                {"objects": list(self.objects)}
                if self.objects
                else {"from_field": self.from_field}
            ),
        }


@dataclass(frozen=True, slots=True)
class CapResultLifeLoss:
    minimum: int
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        _integer(self.minimum, field="result life floor minimum")

    def to_dict(self) -> dict[str, Any]:
        return {"op": "cap_result_life_loss", "minimum": self.minimum}


@dataclass(frozen=True, slots=True)
class ReplaceDrawWithScheduledResult:
    """Change one draw into the result of a specific scheduled replacement."""

    grant_id: str
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.grant_id) is not str or not self.grant_id:
            raise ReplacementOperationError("A scheduled draw result requires its committed grant")

    def to_dict(self) -> dict[str, Any]:
        return {"op": "replace_draw_with_scheduled_result", "grant_id": self.grant_id}


@dataclass(frozen=True, slots=True)
class ReplaceDrawWithLibraryChoice:
    """Replace one draw with its controller's public library category choice."""

    schema_version: int = OPERATION_SCHEMA_VERSION
    remainder_order: str = "chosen"

    def __post_init__(self) -> None:
        if (type(self.schema_version) is not int or self.schema_version != OPERATION_SCHEMA_VERSION
                or type(self.remainder_order) is not str or self.remainder_order not in {"chosen", "random"}):
            raise ReplacementOperationError("A library draw replacement requires a supported remainder policy")

    def to_dict(self) -> dict[str, Any]:
        # Preserve the byte shape of the existing player-ordered effect.
        result = {"op": "replace_draw_with_library_choice"}
        if self.remainder_order == "random":
            result["remainder_order"] = self.remainder_order
        return result


@dataclass(frozen=True, slots=True)
class PreventDraw:
    """Replace one card-draw event with no draw result."""

    schema_version: int = OPERATION_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {"op": "prevent_draw"}


@dataclass(frozen=True, slots=True)
class CreateResultDraws:
    """Replace one draw with a new fixed-count draw instruction.

    The application layer binds the result recipient and the producing effect
    identity. The original affected player still chooses replacement order.
    """

    count: int
    schema_version: int = OPERATION_SCHEMA_VERSION
    recipient: str | None = None

    def __post_init__(self) -> None:
        _integer(self.count, field="result draw count", minimum=1)
        if self.recipient is not None and (
            type(self.recipient) is not str or not self.recipient
        ):
            raise ReplacementOperationError("A result draw recipient requires a player ID")

    def to_dict(self) -> dict[str, Any]:
        result = {"op": "create_result_draws", "count": self.count}
        if self.recipient is not None:
            result["recipient"] = self.recipient
        return result


WIN_INSTEAD_OF_EMPTY_DRAW = "win_instead_of_empty_draw"


@dataclass(frozen=True, slots=True)
class WinInsteadOfEmptyDraw:
    """Replace one draw from an empty library with an instruction to win."""

    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != OPERATION_SCHEMA_VERSION:
            raise ReplacementOperationError("Unsupported draw-to-win result version")

    def to_dict(self) -> dict[str, Any]:
        return {"op": WIN_INSTEAD_OF_EMPTY_DRAW}


EXILE_TURN_PLAY_DRAW_RESULT = "exile_top_for_turn_play"
LINKED_EXILE_TURN_PLAY_DRAW_RESULT = "linked_exile_for_turn_play"


@dataclass(frozen=True, slots=True)
class ExileTopForTurnPlayInsteadOfDraw:
    """Replace one draw with the fixed top-two exile and play result."""

    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != OPERATION_SCHEMA_VERSION:
            raise ReplacementOperationError("Unsupported draw-to-exile result version")

    def to_dict(self) -> dict[str, Any]:
        return {"op": EXILE_TURN_PLAY_DRAW_RESULT}


@dataclass(frozen=True, slots=True)
class LinkedExileDrawInsteadOfDraw:
    """Replace one draw by exiling the top card face up linked to its source."""

    source_object_id: str
    source_logical_object_id: str
    ability_pair: str
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != OPERATION_SCHEMA_VERSION:
            raise ReplacementOperationError("Unsupported linked draw-to-exile result version")
        for label, value in (
            ("source_object_id", self.source_object_id),
            ("source_logical_object_id", self.source_logical_object_id),
            ("ability_pair", self.ability_pair),
        ):
            if type(value) is not str or not value or value != value.strip():
                raise ReplacementOperationError(f"Linked draw-to-exile requires a nonempty {label}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": LINKED_EXILE_TURN_PLAY_DRAW_RESULT,
            "source_object_id": self.source_object_id,
            "source_logical_object_id": self.source_logical_object_id,
            "ability_pair": self.ability_pair,
        }


@dataclass(frozen=True, slots=True)
class DiscardInsteadOfDraw:
    """Replace one draw with one discard attempt and its draw-or-mill result."""

    schema_version: int = OPERATION_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {"op": "discard_instead_of_draw"}


@dataclass(frozen=True, slots=True)
class DredgeDraw:
    """Replace one draw with the closed CR 702.52 Dredge result."""

    source_ref: str
    source_object_id: str
    source_zone_change_counter: int
    mill_count: int
    schema_version: int = OPERATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        for field_name, value in (
            ("source_ref", self.source_ref),
            ("source_object_id", self.source_object_id),
        ):
            if type(value) is not str or not value:
                raise ReplacementOperationError(
                    f"{_DREDGE_LABEL}{field_name} must be a nonempty string"
                )
        _integer(
            self.source_zone_change_counter,
            field="Dredge source zone-change counter",
            minimum=0,
        )
        _integer(self.mill_count, field="Dredge mill count", minimum=1)

    def to_dict(self) -> dict[str, Any]:
        return {
            "op": "dredge_draw",
            "source_ref": self.source_ref,
            "source_object_id": self.source_object_id,
            "source_zone_change_counter": self.source_zone_change_counter,
            "mill_count": self.mill_count,
        }


@dataclass(frozen=True, slots=True)
class ApplyEntryCounterReplacement:
    """Ephemeral choice adapter; persisted choices retain the original effect."""

    event_id: str
    effect: Any
    member_event_ids: tuple[str, ...] = ()

    def __post_init__(self):
        if type(self.event_id) is not str or not self.event_id:
            raise ReplacementOperationError('Entry counter adapter requires an event identity')
        if (not isinstance(self.member_event_ids, tuple)
                or any(type(value) is not str or not value for value in self.member_event_ids)
                or len(set(self.member_event_ids)) != len(self.member_event_ids)
                or self.event_id in self.member_event_ids):
            raise ReplacementOperationError("Entry counter adapter members require distinct current event identities")
        from .model import ReplacementEffect
        if not isinstance(self.effect, ReplacementEffect) or self.effect.event_kind != 'counter.place':
            raise ReplacementOperationError('Entry counter adapter requires a typed counter effect')

    def to_dict(self):
        raise ReplacementOperationError('Entry counter choice adapters are reconstructed, never serialized')


ReplacementOperation: TypeAlias = (
    SetField
    | OpenTributeEntryChoice
    | CompleteTributeEntryChoice
    | DevourEntryOperation
    | EntryCardNameChoice
    | GraveyardCopyEntryOperation
    | LinkedGraveyardEntryOperation
    | AmplifyEntryOperation
    | AddAmount
    | MultiplyAmount
    | HalveCounterPlacementAmount
    | PreventAmount
    | ReplaceCombatDamageWithCountersMill
    | PreventUsingShield
    | RedirectDamage
    | AppendValues
    | UnionValues
    | CreateNestedEvent
    | CreateAffectedObjectCounter
    | CreateCountedEntryCounters
    | TransferEntryCounters
    | ChosenTransferEntryCounters
    | RevealForOwnerLibraryShuffle
    | AddAffectedObjectCounter
    | ApplyEntryCounterReplacement
    | GrantAffectedObjectSubtype
    | GrantAffectedObjectKeyword
    | CreateAdditionalToken
    | MultiplyTokenCreation
    | ReplaceCreatureTokenDefinition
    | ChooseReplacementTokenDefinition
    | ReplacePredefinedArtifactTokenSet
    | ReserveZoneChange
    | CapResultLifeLoss
    | PreventDraw
    | ReplaceDrawWithScheduledResult
    | ReplaceDrawWithLibraryChoice
    | CreateResultDraws
    | ExileTopForTurnPlayInsteadOfDraw
    | LinkedExileDrawInsteadOfDraw
    | WinInsteadOfEmptyDraw
    | DiscardInsteadOfDraw
    | DredgeDraw
)


_TYPED_OPERATION_TYPES = (
    SetField,
    OpenTributeEntryChoice,
    CompleteTributeEntryChoice,
    EntryCardNameChoice,
    DevourEntryOperation,
    GraveyardCopyEntryOperation,
    LinkedGraveyardEntryOperation,
    AmplifyEntryOperation,
    AddAmount,
    MultiplyAmount,
    HalveCounterPlacementAmount,
    PreventAmount,
    ReplaceCombatDamageWithCountersMill,
    PreventUsingShield,
    RedirectDamage,
    AppendValues,
    UnionValues,
    CreateNestedEvent,
    CreateAffectedObjectCounter,
    CreateCountedEntryCounters,
    TransferEntryCounters,
    ChosenTransferEntryCounters,
    RevealForOwnerLibraryShuffle,
    AddAffectedObjectCounter,
    ApplyEntryCounterReplacement,
    GrantAffectedObjectSubtype,
    GrantAffectedObjectKeyword,
    CreateAdditionalToken,
    MultiplyTokenCreation,
    ReplaceCreatureTokenDefinition,
    ChooseReplacementTokenDefinition,
    ReplacePredefinedArtifactTokenSet,
    ReserveZoneChange,
    CapResultLifeLoss,
    PreventDraw,
    ReplaceDrawWithScheduledResult,
    ReplaceDrawWithLibraryChoice,
    CreateResultDraws,
    ExileTopForTurnPlayInsteadOfDraw,
    LinkedExileDrawInsteadOfDraw,
    WinInsteadOfEmptyDraw,
    DiscardInsteadOfDraw,
    DredgeDraw,
)


def _dredge_draw_from_dict(
    value: Mapping[str, Any],
    *,
    operation: str,
) -> DredgeDraw:
    _exact_fields(
        value,
        {
            "op",
            "source_ref",
            "source_object_id",
            "source_zone_change_counter",
            "mill_count",
        },
        operation=operation,
    )
    source_ref = value["source_ref"]
    source_object_id = value["source_object_id"]
    if type(source_ref) is not str or not source_ref:
        raise ReplacementOperationError(
            "Dredge source_ref must be a nonempty string"
        )
    if type(source_object_id) is not str or not source_object_id:
        raise ReplacementOperationError(
            "Dredge source_object_id must be a nonempty string"
        )
    return DredgeDraw(
        source_ref=source_ref,
        source_object_id=source_object_id,
        source_zone_change_counter=_integer(
            value["source_zone_change_counter"],
            field="Dredge source zone-change counter",
            minimum=0,
        ),
        mill_count=_integer(
            value["mill_count"],
            field="Dredge mill count",
            minimum=1,
        ),
    )


def _affected_object_counter_from_dict(
    value: Mapping[str, Any],
    *,
    operation: str,
) -> CreateAffectedObjectCounter:
    fields = {"op", "counter_name", "amount", "placing_player", "source_ref", "sequence"}
    if operation == "create_affected_object_counter" and value.get("exile_only") is True:
        fields.add("exile_only")
    _exact_fields(value, fields, operation=operation)
    return CreateAffectedObjectCounter(
        counter_name=value["counter_name"],
        amount=_integer(
            value["amount"],
            field="affected-object counter amount",
            minimum=1,
        ),
        placing_player=value["placing_player"],
        source_ref=value["source_ref"],
        sequence=_integer(
            value["sequence"],
            field="affected-object counter sequence",
            minimum=0,
        ),
        exile_only=value.get("exile_only", False),
    )


def _affected_object_keyword_from_dict(
    value: Mapping[str, Any],
    *,
    operation: str,
) -> GrantAffectedObjectKeyword:
    _exact_fields(
        value,
        {"op", "keyword", "sequence"},
        operation=operation,
    )
    return GrantAffectedObjectKeyword(
        keyword=value["keyword"],
        sequence=_integer(
            value["sequence"],
            field="affected-object keyword sequence",
            minimum=0,
        ),
    )


def _additional_token_from_dict(
    value: Mapping[str, Any],
    *,
    operation: str,
) -> CreateAdditionalToken:
    _exact_fields(
        value,
        {
            "op",
            "name",
            "quantity",
            "characteristics",
            "card_types",
            "subtypes",
            "handler_id",
            "source_ref",
        },
        operation=operation,
    )
    characteristics = value["characteristics"]
    card_types = value["card_types"]
    subtypes = value["subtypes"]
    if not isinstance(characteristics, Mapping):
        raise ReplacementOperationError(
            "Additional token characteristics must be an object"
        )
    if not isinstance(card_types, (list, tuple)) or not isinstance(
        subtypes, (list, tuple)
    ):
        raise ReplacementOperationError(
            "Additional token type fields must be arrays"
        )
    return CreateAdditionalToken(
        name=value["name"],
        quantity=value["quantity"],
        characteristics=FrozenMap(characteristics),
        card_types=tuple(card_types),
        subtypes=tuple(subtypes),
        handler_id=value["handler_id"],
        source_ref=value["source_ref"],
    )


def _token_multiplier_from_dict(
    value: Mapping[str, Any],
    *,
    operation: str,
) -> MultiplyTokenCreation:
    fields = {"op", "factor", "handler_id", "source_ref"}
    if "creature_only" in value:
        if value["creature_only"] is not True:
            raise ReplacementOperationError("Creature-only multiplication must use its canonical wire value")
        fields.add("creature_only")
    _exact_fields(value, fields, operation=operation)
    return MultiplyTokenCreation(
        creature_only="creature_only" in value,
        factor=_integer(
            value["factor"],
            field="token multiplier factor",
            minimum=2,
        ),
        handler_id=value["handler_id"],
        source_ref=value["source_ref"],
    )


def _redirect_damage_from_dict(
    value: Mapping[str, Any],
    *,
    operation: str,
) -> RedirectDamage:
    optional = {key: value[key] for key in (
        'target_scope_facts', 'target_combat_partners', 'target_colors', 'target_supertypes',
        'maximum_damage', 'maximum_damage_v2',
    ) if key in value}
    if "maximum_damage_v2" in optional:
        if "maximum_damage" in optional:
            raise ReplacementOperationError("Conflicting redirection limits")
        optional["maximum_damage"] = _integer(
            optional["maximum_damage_v2"], field="multi-point redirection", minimum=2,
        )
    elif "maximum_damage" in optional and optional["maximum_damage"] != 1:
        raise ReplacementOperationError("Legacy redirection requires one damage")
    value={key:val for key,val in value.items() if key not in optional}
    _exact_fields(
        value,
        {
            "op",
            "target",
            "target_kind",
            "target_controller",
            "target_object_id",
            "target_logical_object_id",
            "target_owner",
            "target_types",
            "target_subtypes",
        },
        operation=operation,
    )
    target_types = value["target_types"]
    target_subtypes = value["target_subtypes"]
    if not isinstance(target_types, (list, tuple)) or not isinstance(
        target_subtypes, (list, tuple)
    ):
        raise ReplacementOperationError(
            "Damage redirection type fields must be arrays"
        )
    return RedirectDamage(
        maximum_damage=_integer(optional['maximum_damage'], field='maximum redirected damage') if 'maximum_damage' in optional else None,
        target_scope_facts=optional.get('target_scope_facts',()),
        target_combat_partners=optional.get('target_combat_partners',()),
        target_colors=optional.get('target_colors',()),
        target_supertypes=optional.get('target_supertypes',()),
        target=str(value["target"] or ""),
        target_kind=str(value["target_kind"] or ""),
        target_controller=str(value["target_controller"] or ""),
        target_object_id=(
            str(value["target_object_id"])
            if value["target_object_id"] is not None
            else None
        ),
        target_logical_object_id=(
            str(value["target_logical_object_id"])
            if value["target_logical_object_id"] is not None
            else None
        ),
        target_owner=(
            str(value["target_owner"])
            if value["target_owner"] is not None
            else None
        ),
        target_types=tuple(str(item) for item in target_types),
        target_subtypes=tuple(str(item) for item in target_subtypes),
    )


_ZONE_OUTCOME_OPERATION_DECODERS = {
    SELF_GRAVEYARD_SHUFFLE_OPERATION: RevealForOwnerLibraryShuffle.from_dict,
    ENTRY_COUNTER_TRANSFER_OPERATION: TransferEntryCounters.from_dict,
    CHOSEN_ENTRY_COUNTER_TRANSFER_OPERATION: ChosenTransferEntryCounters.from_dict,
    "create_counted_entry_counters": CreateCountedEntryCounters.from_dict,
}


def _result_draws_from_dict(
    value: Mapping[str, Any], *, operation: str
) -> CreateResultDraws:
    fields = {"op", "count"}
    recipient = value.get("recipient")
    if "recipient" in value:
        fields.add("recipient")
        if recipient is None:
            raise ReplacementOperationError("A result draw recipient requires a player ID")
    _exact_fields(value, fields, operation=operation)
    return CreateResultDraws(
        _integer(value["count"], field="result draw count", minimum=1),
        recipient=recipient,
    )


def _draw_operation_from_dict(value: Mapping[str, Any], operation: str) -> ReplacementOperation | None:
    op = operation
    if op == "prevent_draw":
        _exact_fields(value, {"op"}, operation=op)
        return PreventDraw()
    if op == "replace_draw_with_scheduled_result":
        _exact_fields(value, {"op", "grant_id"}, operation=op)
        return ReplaceDrawWithScheduledResult(value["grant_id"])
    if op == "replace_draw_with_library_choice":
        if "remainder_order" in value:
            _exact_fields(value, {"op", "remainder_order"}, operation=op)
            if type(value["remainder_order"]) is not str or value["remainder_order"] != "random":
                raise ReplacementOperationError("The explicit library remainder must use random order")
            return ReplaceDrawWithLibraryChoice(remainder_order="random")
        _exact_fields(value, {"op"}, operation=op)
        return ReplaceDrawWithLibraryChoice()
    if op == "create_result_draws":
        return _result_draws_from_dict(value, operation=op)
    if op == WIN_INSTEAD_OF_EMPTY_DRAW:
        _exact_fields(value, {"op"}, operation=op)
        return WinInsteadOfEmptyDraw()
    if op == EXILE_TURN_PLAY_DRAW_RESULT:
        _exact_fields(value, {"op"}, operation=op)
        return ExileTopForTurnPlayInsteadOfDraw()
    if op == LINKED_EXILE_TURN_PLAY_DRAW_RESULT:
        _exact_fields(
            value,
            {"op", "source_object_id", "source_logical_object_id", "ability_pair"},
            operation=op,
        )
        return LinkedExileDrawInsteadOfDraw(
            source_object_id=value["source_object_id"],
            source_logical_object_id=value["source_logical_object_id"],
            ability_pair=value["ability_pair"],
        )
    if op == "discard_instead_of_draw":
        _exact_fields(value, {"op"}, operation=op)
        return DiscardInsteadOfDraw()
    if op == "dredge_draw":
        return _dredge_draw_from_dict(value, operation=op)
    return None


def _prevent_amount_from_dict(value):
    op = "prevent"
    if value.get("schema_version") == OPPONENTS_DAMAGE_MILL_VERSION or "mill_opponents_of" in value:
        _exact_fields(value, {"op", "schema_version", "mill_opponents_of"}, operation=op)
        return PreventAmount(schema_version=value["schema_version"], mill_opponents_of=value["mill_opponents_of"])
    if value.get("schema_version") == TWICE_DAMAGE_MILL_VERSION or "mill_player" in value:
        _exact_fields(value, {"op", "schema_version", "mill_player"}, operation=op)
        return PreventAmount(schema_version=value["schema_version"], mill_player=value["mill_player"])
    if value.get("schema_version") == SOURCE_INCARNATION_COUNTER_PREVENTION_VERSION or "source_incarnation_counter" in value:
        _exact_fields(value, {"op", "schema_version", "source_incarnation_counter"}, operation=op)
        return PreventAmount(schema_version=value["schema_version"],
                             source_incarnation_counter=StaticPreventionCounterSource.from_dict(value["source_incarnation_counter"]))
    if value.get("schema_version") in (TRACK_UNPREVENTABLE_AMOUNT_VERSION, HALF_ROUNDED_UP_PREVENTION_VERSION):
        _exact_fields(value, {"op", "schema_version"}, operation=op)
        return PreventAmount(schema_version=value["schema_version"])
    if "draw_for_combat_players" in value or value.get("schema_version") == 4:
        _exact_fields(value, {"op", "schema_version", "draw_for_combat_players"}, operation=op)
        return PreventAmount(schema_version=value["schema_version"], draw_for_combat_players=value["draw_for_combat_players"])
    if "life_gain_player" in value or value.get("schema_version") == 3:
        _exact_fields(value, {"op", "schema_version", "life_gain_player"}, operation=op)
        return PreventAmount(schema_version=value["schema_version"], life_gain_player=value["life_gain_player"])
    if "counter_placing_player" in value or value.get("schema_version") == COUNTER_AFTERMATH_PREVENTION_VERSION:
        _exact_fields(value, {"op", "schema_version", "counter_placing_player"}, operation=op)
        return PreventAmount(schema_version=value["schema_version"], counter_placing_player=value["counter_placing_player"])
    if "schema_version" in value or "damage_remaining" in value:
        _exact_fields(value, {"op", "schema_version", "damage_remaining"}, operation=op)
        remaining = _integer(value["damage_remaining"], field="damage remaining", minimum=1)
        return PreventAmount(schema_version=value["schema_version"], damage_remaining=remaining)
    expected = {"op", "amount"} if "amount" in value else {"op"}
    _exact_fields(value, expected, operation=op)
    return PreventAmount(
        _integer(value["amount"], field="prevent amount", minimum=0)
        if "amount" in value
        else None
    )


def operation_from_dict(value: Mapping[str, Any]) -> ReplacementOperation:
    if not isinstance(value, Mapping):
        raise ReplacementOperationError(
            "Replacement operations must be objects"
        )
    op = str(value.get("op") or "")
    if op in {'open_tribute_entry_choice','complete_tribute_entry_choice'}:
        try:return (OpenTributeEntryChoice if op=='open_tribute_entry_choice' else CompleteTributeEntryChoice).from_dict(value)
        except ValueError as exc:raise ReplacementOperationError(str(exc)) from exc
    if op=='prepare_devour_entry':return DevourEntryOperation.from_dict(value)
    if op=="prepare_graveyard_copy_pair":return GraveyardCopyEntryOperation.from_dict(value)
    if op == LINKED_GRAVEYARD_ENTRY_OPERATION:
        try:
            return LinkedGraveyardEntryOperation.from_dict(value)
        except ValueError as exc:
            raise ReplacementOperationError(str(exc)) from exc
    if op == ENTRY_CARD_NAME_OPERATION:
        try:
            return EntryCardNameChoice.from_dict(value)
        except ValueError as exc:
            raise ReplacementOperationError(str(exc)) from exc
    if op == "prepare_amplify_entry":
        try:
            return AmplifyEntryOperation.from_dict(value)
        except ValueError as exc:
            raise ReplacementOperationError(str(exc)) from exc
    if decoder := _ZONE_OUTCOME_OPERATION_DECODERS.get(op):
        try:
            return decoder(value)
        except ValueError as exc:
            raise ReplacementOperationError(str(exc)) from exc
    if op == "set":
        _exact_fields(value, {"op", "field", "value"}, operation=op)
        return SetField(_field(value["field"], operation=op), value["value"])
    if op == "add":
        _exact_fields(value, {"op", "field", "amount"}, operation=op)
        return AddAmount(
            _field(value["field"], operation=op),
            _integer(value["amount"], field="add amount"),
        )
    if op == "multiply":
        _exact_fields(value, {"op", "field", "factor"}, operation=op)
        return MultiplyAmount(
            _field(value["field"], operation=op),
            _integer(value["factor"], field="multiply factor", minimum=0),
        )
    if op == "halve_counter_placement_amount":
        _exact_fields(value, {"op"}, operation=op)
        return HalveCounterPlacementAmount()
    if op == "prevent":
        return _prevent_amount_from_dict(value)
    if op == COMBAT_DAMAGE_COUNTERS_MILL_OPERATION:
        _exact_fields(value, {"op", "source_ref"}, operation=op)
        return ReplaceCombatDamageWithCountersMill(source_ref=value["source_ref"])
    if op == "prevent_using_shield":
        _exact_fields(
            value,
            {"op", "shield_id", "remaining", "consume_on_application"},
            operation=op,
        )
        remaining = value["remaining"]
        if remaining is not None:
            remaining = _integer(
                remaining,
                field="shield remaining amount",
                minimum=1,
            )
        if type(value["consume_on_application"]) is not bool:
            raise ReplacementOperationError(
                "Shield consumption policy must be a boolean"
            )
        return PreventUsingShield(
            shield_id=str(value["shield_id"] or ""),
            remaining=remaining,
            consume_on_application=value["consume_on_application"],
        )
    if op == "redirect_damage":
        return _redirect_damage_from_dict(value, operation=op)
    if op in {"append", "union"}:
        _exact_fields(value, {"op", "field", "values"}, operation=op)
        values = value["values"]
        if not isinstance(values, (list, tuple)):
            raise ReplacementOperationError(
                f"Replacement {op} values must be an array"
            )
        operation_type = AppendValues if op == "append" else UnionValues
        return operation_type(
            _field(value["field"], operation=op), tuple(values)
        )
    if op == "nested_event":
        _exact_fields(value, {"op", "event"}, operation=op)
        event = value["event"]
        if not isinstance(event, Mapping):
            raise ReplacementOperationError(
                "Nested replacement operation requires an event object"
            )
        return CreateNestedEvent(FrozenMap(event))
    if op == "create_affected_object_counter":
        return _affected_object_counter_from_dict(value, operation=op)
    if op == "add_affected_object_counter":
        base = _affected_object_counter_from_dict(value, operation=op)
        return AddAffectedObjectCounter(base.counter_name, base.amount, base.placing_player, base.source_ref, base.sequence)
    if op == "grant_affected_object_subtype":
        _exact_fields(value, {"op", "subtype", "sequence"}, operation=op)
        return GrantAffectedObjectSubtype(value["subtype"], _integer(value["sequence"], field="entry subtype sequence", minimum=0))
    if op == "grant_affected_object_keyword":
        return _affected_object_keyword_from_dict(value, operation=op)
    if op == "create_additional_token":
        return _additional_token_from_dict(value, operation=op)
    if op == "multiply_token_creation":
        return _token_multiplier_from_dict(value, operation=op)
    if op == OPTIONAL_TOKEN_DEFINITION:
        try:
            return ChooseReplacementTokenDefinition.from_dict(value)
        except (TypeError, ValueError, KeyError) as exc:
            raise ReplacementOperationError(str(exc)) from exc
    if op == "replace_creature_token_definition":
        _exact_fields(value, {"op", "name", "characteristics", "handler_id", "source_ref"}, operation=op)
        return ReplaceCreatureTokenDefinition(
            name=value["name"], characteristics=value["characteristics"],
            handler_id=value["handler_id"], source_ref=value["source_ref"],
        )
    if op == "replace_predefined_artifact_token_set":
        _exact_fields(value, {"op", "handler_id", "source_ref"}, operation=op)
        return ReplacePredefinedArtifactTokenSet(value["handler_id"], value["source_ref"])
    if op == "reserve_zone_change":
        if "objects" in value:
            _exact_fields(value, {"op", "objects"}, operation=op)
            objects = value["objects"]
            if not isinstance(objects, (list, tuple)):
                raise ReplacementOperationError(
                    "Zone-change reservation objects must be an array"
                )
            return ReserveZoneChange(objects=tuple(str(item) for item in objects))
        _exact_fields(value, {"op", "from_field"}, operation=op)
        return ReserveZoneChange(from_field=_field(value["from_field"], operation=op))
    if op == "cap_result_life_loss":
        _exact_fields(value, {"op", "minimum"}, operation=op)
        return CapResultLifeLoss(
            _integer(value["minimum"], field="result life floor minimum")
        )
    draw_operation = _draw_operation_from_dict(value, op)
    if draw_operation is not None:
        return draw_operation
    raise ReplacementOperationError(
        f"Unsupported replacement operation {op!r}"
    )


def lower_operation(value: Any) -> ReplacementOperation:
    if isinstance(value, _TYPED_OPERATION_TYPES):
        return value
    if not isinstance(value, Mapping):
        raise ReplacementOperationError(
            "Replacement operations must lower from objects"
        )
    return operation_from_dict(value)


def operation_to_dict(value: ReplacementOperation) -> dict[str, Any]:
    if not isinstance(value, _TYPED_OPERATION_TYPES):
        raise ReplacementOperationError("Unknown typed replacement operation")
    return value.to_dict()
