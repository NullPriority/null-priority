from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import hashlib
from typing import Any, ClassVar, Mapping

from .damage_recipient_types import guarantees_damageable
from .affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation
from .object_predicate import ObjectQueryError, ObjectQuerySpec
from .util import stable_json


class FixedDamageSetError(ValueError):
    """A fixed simultaneous damage-set descriptor or snapshot is invalid."""


def nonwhite_creature_query() -> ObjectQuerySpec:
    """The untargeted battlefield set includes colorless creatures and excludes any white."""
    return ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), colors_none=("W",))


class PlayerDamageRelation(str, Enum):
    ALL = "all"
    OPPONENTS = "opponents"


_PLAYER_GROUP_FIELDS = frozenset({"kind", "relation"})
_LEGACY_PERMANENT_GROUP_FIELDS = frozenset(
    {"kind", "controller_relation", "target_controller", "query"}
)
_PERMANENT_GROUP_FIELDS = _LEGACY_PERMANENT_GROUP_FIELDS | {"exclude_source"}
DEFENDING_CREATURE_DAMAGE_GROUP_KIND = "defending_player_creatures"
DAMAGED_PLAYER_CREATURE_GROUP_KIND = "damaged_player_creatures"
TARGET_PLAYER_DAMAGE_GROUP_KIND = "target_player"
DEALT_LIFE_GAIN_FIELD = "dealt_life_gain_version"
TARGETED_DEALT_LIFE_GAIN_VERSION = 2
DEALT_LIFE_GAIN_CAPABILITY = "damage.batch.dealt_life_gain"


def require_nonempty_string(value: Any, *, field: str) -> str:
    if type(value) is not str or not value:
        raise FixedDamageSetError(f"{field} must be a nonempty string")
    return value


@dataclass(frozen=True, slots=True)
class PlayerDamageGroup:
    relation: PlayerDamageRelation

    def __post_init__(self) -> None:
        if not isinstance(self.relation, PlayerDamageRelation):
            raise FixedDamageSetError("Player damage relation is unsupported")

    def to_dict(self) -> dict[str, str]:
        return {"kind": "players", "relation": self.relation.value}


@dataclass(frozen=True, slots=True)
class PermanentDamageGroup:
    query: ObjectQuerySpec
    controller_relation: PermanentControllerRelation = (
        PermanentControllerRelation.ANY
    )
    target_controller: str | None = None
    exclude_source: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.query, ObjectQuerySpec):
            raise FixedDamageSetError(
                "Permanent damage groups require a typed object query"
            )
        if not isinstance(
            self.controller_relation, PermanentControllerRelation
        ):
            raise FixedDamageSetError(
                "Permanent controller relation is unsupported"
            )
        if self.query.colors_none and (
            self.query != nonwhite_creature_query()
            or self.controller_relation is not PermanentControllerRelation.ANY
            or self.exclude_source
        ):
            raise FixedDamageSetError("Negative-color damage requires the complete nonwhite creature set")
        if self.query.zones != ("battlefield",):
            raise FixedDamageSetError(
                "Fixed permanent damage queries are battlefield-only"
            )
        if self.query.owner is not None or self.query.controller is not None:
            raise FixedDamageSetError(
                "Fixed permanent damage uses a typed controller relation"
            )
        if self.query.include_phased_out:
            raise FixedDamageSetError(
                "Fixed permanent damage excludes phased-out objects"
            )
        if self.query.known_to_actor is not None:
            raise FixedDamageSetError(
                "Public battlefield damage queries do not use knowledge predicates"
            )
        if type(self.exclude_source) is not bool:
            raise FixedDamageSetError(
                "Fixed permanent damage source exclusion must be boolean"
            )
        if self.query.exclude_ref is not None:
            raise FixedDamageSetError(
                "Fixed permanent damage uses its typed source-exclusion flag"
            )
        if self.controller_relation is PermanentControllerRelation.ACTOR and (
            not self.exclude_source or self.query != ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
        ):
            raise FixedDamageSetError("Actor-controlled damage requires the exact other-creature group")
        if not guarantees_damageable(
            types_all=self.query.types_all, types_any=self.query.types_any
        ):
            raise FixedDamageSetError(
                "Fixed permanent damage queries must select only damageable types"
            )
        if self.controller_relation is PermanentControllerRelation.TARGET_PLAYER:
            require_nonempty_string(
                self.target_controller,
                field="Permanent target controller",
            )
        elif self.target_controller is not None:
            raise FixedDamageSetError(
                "Only target-player damage groups accept a target controller"
            )

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "kind": "permanents",
            "controller_relation": self.controller_relation.value,
            "target_controller": self.target_controller,
            "query": self.query.canonical_dict(),
        }
        if self.exclude_source:
            payload["exclude_source"] = True
        return payload


@dataclass(frozen=True, slots=True)
class CombatPlayerCreatureDamageGroup:
    kind: ClassVar[str]
    player: str
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise FixedDamageSetError("Combat player creature damage requires its exact version")
        require_nonempty_string(self.player, field="Combat player")

    def to_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "schema_version": self.schema_version, "player": self.player}

    def affected_set(self) -> AffectedPermanentSetSpec:
        return AffectedPermanentSetSpec(
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
            controller_relation=PermanentControllerRelation.TARGET_PLAYER, target_controller=self.player,
        )


class DefendingCreatureDamageGroup(CombatPlayerCreatureDamageGroup):
    __slots__ = ()
    kind = DEFENDING_CREATURE_DAMAGE_GROUP_KIND


class DamagedPlayerCreatureGroup(CombatPlayerCreatureDamageGroup):
    __slots__ = ()
    kind = DAMAGED_PLAYER_CREATURE_GROUP_KIND


@dataclass(frozen=True, slots=True)
class TargetPlayerDamageGroup:
    target: str
    schema_version: int = 1
    allow_controller: bool = True

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise FixedDamageSetError("Target player damage requires its exact version")
        if type(self.allow_controller) is not bool:
            raise FixedDamageSetError("Target player self-targeting flag must be boolean")
        require_nonempty_string(self.target, field="Target player")

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "kind": TARGET_PLAYER_DAMAGE_GROUP_KIND,
            "schema_version": self.schema_version,
            "target": self.target,
        }
        if not self.allow_controller:
            payload["allow_controller"] = False
        return payload


FixedDamageGroup = (
    PlayerDamageGroup
    | PermanentDamageGroup
    | DefendingCreatureDamageGroup
    | DamagedPlayerCreatureGroup
    | TargetPlayerDamageGroup
)


def _group_from_dict(value: Mapping[str, Any]) -> FixedDamageGroup:
    if not isinstance(value, Mapping):
        raise FixedDamageSetError("Fixed damage groups must be objects")
    kind = value.get("kind")
    if kind == "players":
        if frozenset(value) != _PLAYER_GROUP_FIELDS:
            raise FixedDamageSetError(
                "Player damage group fields must be exactly kind and relation"
            )
        try:
            return PlayerDamageGroup(PlayerDamageRelation(value["relation"]))
        except (TypeError, ValueError) as exc:
            raise FixedDamageSetError(
                "Player damage relation is unsupported"
            ) from exc
    if kind == TARGET_PLAYER_DAMAGE_GROUP_KIND:
        fields = set(value)
        if fields not in ({"kind", "schema_version", "target"}, {"kind", "schema_version", "target", "allow_controller"}):
            raise FixedDamageSetError("Target player damage fields are closed")
        return TargetPlayerDamageGroup(
            target=value["target"],
            schema_version=value["schema_version"],
            allow_controller=value.get("allow_controller", True),
        )
    if kind in (DEFENDING_CREATURE_DAMAGE_GROUP_KIND, DAMAGED_PLAYER_CREATURE_GROUP_KIND):
        if set(value) != {"kind", "schema_version", "player"}:
            raise FixedDamageSetError("Combat player creature damage fields are closed")
        group = DefendingCreatureDamageGroup if kind == DEFENDING_CREATURE_DAMAGE_GROUP_KIND else DamagedPlayerCreatureGroup
        return group(value["player"], value["schema_version"])
    if kind != "permanents":
        raise FixedDamageSetError("Fixed damage group kind is unsupported")
    fields = frozenset(value)
    if fields not in {
        _LEGACY_PERMANENT_GROUP_FIELDS,
        _PERMANENT_GROUP_FIELDS,
    }:
        raise FixedDamageSetError(
            "Permanent damage group fields are incomplete or unknown"
        )
    try:
        relation = PermanentControllerRelation(value["controller_relation"])
        query = ObjectQuerySpec.from_dict(value["query"])
    except (KeyError, TypeError, ValueError, ObjectQueryError) as exc:
        raise FixedDamageSetError(
            "Permanent damage group descriptor is malformed"
        ) from exc
    return PermanentDamageGroup(
        query=query,
        controller_relation=relation,
        target_controller=value["target_controller"],
        exclude_source=value.get("exclude_source", False),
    )


@dataclass(frozen=True, slots=True)
class FixedDamageSetSpec:
    groups: tuple[FixedDamageGroup, ...]

    def __post_init__(self) -> None:
        groups = tuple(self.groups)
        if not groups:
            raise FixedDamageSetError(
                "Fixed damage sets require at least one recipient group"
            )
        if any(
            not isinstance(group, (PlayerDamageGroup, PermanentDamageGroup, DefendingCreatureDamageGroup,
                                   DamagedPlayerCreatureGroup, TargetPlayerDamageGroup))
            for group in groups
        ):
            raise FixedDamageSetError(
                "Fixed damage sets require typed recipient groups"
            )
        if len(groups) != 1 and any(
            isinstance(group, PermanentDamageGroup) and group.controller_relation is PermanentControllerRelation.ACTOR
            for group in groups
        ):
            raise FixedDamageSetError("The actor-controlled creature group is a complete damage result")
        if len(groups) != 1 and any(
            isinstance(group, PermanentDamageGroup) and group.query.colors_none for group in groups
        ):
            raise FixedDamageSetError("The nonwhite creature set cannot be combined with other groups")
        serialized = [stable_json(group.to_dict()) for group in groups]
        if len(serialized) != len(set(serialized)):
            raise FixedDamageSetError(
                "Fixed damage sets cannot repeat an identical recipient group"
            )
        object.__setattr__(self, "groups", groups)

    def to_dict(self) -> dict[str, Any]:
        return {"groups": [group.to_dict() for group in self.groups]}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "FixedDamageSetSpec":
        if not isinstance(value, Mapping) or frozenset(value) != {"groups"}:
            raise FixedDamageSetError(
                "Fixed damage set fields must be exactly groups"
            )
        raw_groups = value["groups"]
        if not isinstance(raw_groups, (list, tuple)):
            raise FixedDamageSetError("Fixed damage groups must be an array")
        return cls(tuple(_group_from_dict(group) for group in raw_groups))

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            stable_json(self.to_dict()).encode("utf-8")
        ).hexdigest()


def dealt_life_gain_group_is_closed(spec):
    return (isinstance(spec, FixedDamageSetSpec)
            and spec.groups == (PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),))


__all__ = [
    "CombatPlayerCreatureDamageGroup",
    "DamagedPlayerCreatureGroup",
    "DefendingCreatureDamageGroup",
    "FixedDamageGroup",
    "FixedDamageSetError",
    "FixedDamageSetSpec",
    "PermanentControllerRelation",
    "PermanentDamageGroup",
    "PlayerDamageGroup",
    "PlayerDamageRelation",
    "TARGET_PLAYER_DAMAGE_GROUP_KIND",
    "TargetPlayerDamageGroup",
    "nonwhite_creature_query",
    "require_nonempty_string",
]
