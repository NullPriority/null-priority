from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import hashlib
from typing import Any, Iterable, Mapping

from .event_player_modifier_model import DEFENDING_PLAYER_REFERENCE
from .replacement.immutable import FrozenMap
from .native_rules import native as _quorune_rules_native
from .object_predicate import ObjectQueryError, ObjectQuerySpec
from .object_query import (
    ObjectQueryResult,
    _native_query_plan,
    _validate_native_query_spec,
    query_objects,
    standard_object_matchers_active,
)
from .util import stable_json
from .mana_value_filter import ManaValueComparison, ManaValueFilter
from .rules.influence_snapshot import in_scope

_STOCK_IN_SCOPE = in_scope
_STOCK_MANA_VALUE_MATCHES = ManaValueFilter.matches
_MIN_NATIVE_ROWS = 8
_EXACT_INT_LIMIT = 1 << 53
_MANA_VALUE_CMP_CODES = {
    ManaValueComparison.EQUAL: 0,
    ManaValueComparison.AT_MOST: 1,
    ManaValueComparison.AT_LEAST: 2,
}


class AffectedPermanentSetError(ValueError):
    """A public battlefield-set descriptor or snapshot is invalid."""


class PermanentControllerRelation(str, Enum):
    ANY = "any"
    ACTOR = "actor"
    OPPONENTS = "opponents"
    TARGET_PLAYER = "target_player"


_CONTROLLER_RELATION_CODES = {
    PermanentControllerRelation.ANY: 0,
    PermanentControllerRelation.ACTOR: 1,
    PermanentControllerRelation.OPPONENTS: 2,
    PermanentControllerRelation.TARGET_PLAYER: 3,
}


DEFENDING_PLAYER_UNTAP_SET_FIELD = "defending_player_untap_set_version"
TARGET_UNSPENT_MANA_FIELD = "target_unspent_mana_version"
TARGET_PLAYER_CREATURE_UNTAP_SNAPSHOT_FIELD = "target_player_creature_untap_snapshot_version"
TARGET_OPPONENT_NONLAND_UNTAP_SNAPSHOT_FIELD = "target_opponent_nonland_untap_snapshot_version"
TARGET_OPPONENT_NONLAND_UNTAP_CAPABILITY = "permanent.tap_state.opponent_nonland_untap_snapshot"
UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD = "untargeted_controller_untap_snapshot_version"
COMBAT_PLAYER_LAND_TAP_FIELD = "combat_player_land_tap_version"
COMBAT_DAMAGE_PLAYER_REFERENCE = "$context.target"


MISSING_COLOR_SET_FIELD = "missing_color_version"
MISSING_COLOR_SET_CAPABILITY = "permanent.destroy.creatures_missing_a_color"
MISSING_COLOR_SET_MECHANIC = "fixed-destruction-creatures-missing-a-color"


_SET_FIELDS = frozenset(
    {"controller_relation", "target_controller", "exclude_source", "query"}
)


def _nonempty(value: Any, *, field: str) -> str:
    if type(value) is not str or not value:
        raise AffectedPermanentSetError(f"{field} must be a nonempty string")
    return value


@dataclass(frozen=True, slots=True)
class AffectedPermanentSetSpec:
    """Closed immutable description of one public battlefield object set."""

    query: ObjectQuerySpec
    controller_relation: PermanentControllerRelation = (
        PermanentControllerRelation.ANY
    )
    target_controller: str | None = None
    exclude_source: bool = False
    mana_value_filter: ManaValueFilter | None = None
    missing_color_version: int | None = None
    random_survivor: str | None = None

    def __post_init__(self) -> None:
        if self.random_survivor is not None and (
            type(self.random_survivor) is not str or not self.random_survivor
            or self.query != ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
            or self.controller_relation is not PermanentControllerRelation.ANY or self.exclude_source
            or self.mana_value_filter is not None or self.missing_color_version is not None
        ):
            raise AffectedPermanentSetError("A random survivor requires all current creatures")
        if self.mana_value_filter is not None and not isinstance(self.mana_value_filter,ManaValueFilter):
            raise AffectedPermanentSetError('Affected permanent mana-value filters must be typed')
        if not isinstance(self.query, ObjectQuerySpec):
            raise AffectedPermanentSetError(
                "Affected permanent sets require a typed object query"
            )
        if not isinstance(self.controller_relation, PermanentControllerRelation):
            raise AffectedPermanentSetError(
                "Affected permanent controller relation is unsupported"
            )
        if self.query.zones != ("battlefield",):
            raise AffectedPermanentSetError(
                "Affected permanent sets are battlefield-only"
            )
        if self.query.owner is not None or self.query.controller is not None:
            raise AffectedPermanentSetError(
                "Affected permanent sets use a typed controller relation"
            )
        if self.query.include_phased_out:
            raise AffectedPermanentSetError(
                "Affected permanent sets exclude phased-out objects"
            )
        if self.query.known_to_actor is not None:
            raise AffectedPermanentSetError(
                "Public battlefield sets do not use knowledge predicates"
            )
        if self.query.exclude_ref is not None:
            raise AffectedPermanentSetError(
                "Affected permanent sets use the typed source exclusion"
            )
        if self.missing_color_version is not None and (
            type(self.missing_color_version) is not int or self.missing_color_version != 1
            or self.query != ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
            or self.controller_relation is not PermanentControllerRelation.ANY
            or self.target_controller is not None or self.exclude_source or self.mana_value_filter is not None
        ):
            raise AffectedPermanentSetError("Color-deficiency destruction requires the exact unqualified creature set")
        if type(self.exclude_source) is not bool:
            raise AffectedPermanentSetError(
                "Affected permanent source exclusion must be boolean"
            )
        if (self.mana_value_filter is not None and self.mana_value_filter.uses_cast_spell_mana_value
                and (self.query != ObjectQuerySpec(zones=("battlefield",))
                     or self.controller_relation is not PermanentControllerRelation.ANY or self.exclude_source)):
            raise AffectedPermanentSetError("A committed spell value selects all matching battlefield permanents")
        if self.controller_relation is PermanentControllerRelation.TARGET_PLAYER:
            _nonempty(
                self.target_controller,
                field="Affected permanent target controller",
            )
        elif self.target_controller is not None:
            raise AffectedPermanentSetError(
                "Only target-player sets accept a target controller"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller_relation": self.controller_relation.value,
            "target_controller": self.target_controller,
            "exclude_source": self.exclude_source,
            "query": self.query.canonical_dict(),
            **({'mana_value_filter':self.mana_value_filter.to_dict()} if self.mana_value_filter is not None else {}),
            **({"random_survivor": self.random_survivor} if self.random_survivor is not None else {}),
            **({MISSING_COLOR_SET_FIELD: self.missing_color_version} if self.missing_color_version is not None else {}),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "AffectedPermanentSetSpec":
        if isinstance(value, Mapping) and 'selection_kind' in value:
            from .rules.qualified_destruction import (
                CombatDamagedControllerDestructionSpec, is_combat_damaged_controller_destruction_set,
            )

            if is_combat_damaged_controller_destruction_set(value):
                return CombatDamagedControllerDestructionSpec.from_dict(value)
            from .attachment_destruction_model import AttachmentDestructionSetSpec
            return AttachmentDestructionSetSpec.from_dict(value)
        optional = {"mana_value_filter", MISSING_COLOR_SET_FIELD, "random_survivor"}
        if isinstance(value, Mapping) and "random_survivor" in value and not value["random_survivor"]:
            raise AffectedPermanentSetError("Random survivor selection is missing")
        if (not isinstance(value, Mapping) or frozenset(value) - optional != _SET_FIELDS
                or MISSING_COLOR_SET_FIELD in value and value[MISSING_COLOR_SET_FIELD] is None):
            raise AffectedPermanentSetError(
                "Affected permanent set fields are incomplete or unknown"
            )
        try:
            return cls(
                query=ObjectQuerySpec.from_dict(value["query"]),
                controller_relation=PermanentControllerRelation(
                    value["controller_relation"]
                ),
                target_controller=value["target_controller"],
                exclude_source=value["exclude_source"],
                mana_value_filter=ManaValueFilter.from_dict(value['mana_value_filter']) if 'mana_value_filter' in value else None,
                missing_color_version=value.get(MISSING_COLOR_SET_FIELD),
                random_survivor=value.get("random_survivor"),
            )
        except (
            KeyError,
            TypeError,
            ValueError,
            ObjectQueryError,
        ) as exc:
            if isinstance(exc, AffectedPermanentSetError):
                raise
            raise AffectedPermanentSetError(
                "Affected permanent set descriptor is malformed"
            ) from exc

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            stable_json(self.to_dict()).encode("utf-8")
        ).hexdigest()


_CREATURE_QUERY = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))


@dataclass(frozen=True, slots=True, kw_only=True)
class BoundCreatureSet(AffectedPermanentSetSpec):
    """Resolution-local identities derived by a trusted choice or rules owner."""

    selected: frozenset[tuple[str, str, str]]

    def __post_init__(self) -> None:
        AffectedPermanentSetSpec.__post_init__(self)
        if (
            self.query != _CREATURE_QUERY
            or self.controller_relation not in (
                PermanentControllerRelation.ANY, PermanentControllerRelation.ACTOR
            )
            or self.exclude_source or self.mana_value_filter is not None
            or self.missing_color_version is not None or self.random_survivor is not None
        ):
            raise AffectedPermanentSetError("Expected an unqualified creature set")
        if type(self.selected) is not frozenset or any(
            type(key) is not tuple or len(key) != 3
            or any(type(part) is not str or not part for part in key)
            for key in self.selected
        ):
            raise AffectedPermanentSetError("Invalid bound creature identities")
        if any(len({key[i] for key in self.selected}) != len(self.selected) for i in range(3)):
            raise AffectedPermanentSetError("Ambiguous bound creature identities")

    def to_dict(self) -> dict[str, Any]:
        # For snapshot fingerprints only. No input descriptor may supply recipients.
        result = AffectedPermanentSetSpec.to_dict(self)
        result["bound_creatures"] = [list(key) for key in sorted(self.selected)]
        return result


def bind_creature_set(
    spec: AffectedPermanentSetSpec, *, selected: frozenset[tuple[str, str, str]]
) -> BoundCreatureSet:
    """Narrow a canonical current-creature query after server-side selection."""
    if type(spec) is not AffectedPermanentSetSpec:
        raise AffectedPermanentSetError("Expected a base creature set")
    return BoundCreatureSet(
        query=spec.query, controller_relation=spec.controller_relation,
        target_controller=spec.target_controller, exclude_source=spec.exclude_source,
        mana_value_filter=spec.mana_value_filter, missing_color_version=spec.missing_color_version,
        random_survivor=spec.random_survivor, selected=selected,
    )


def replacement_set_identity(spec):
    """Bind the comparison to exact membership without exposing a recipient list."""
    if not isinstance(spec, BoundCreatureSet):
        return spec.to_dict()
    ordinary = AffectedPermanentSetSpec.to_dict(spec)
    return {**ordinary, "bound_creature_digest": spec.fingerprint}


def split_replacement_set_identity(value):
    """Validate the shape for comparison only. Never decode a bound set."""
    if not isinstance(value, Mapping) or "bound_creature_digest" not in value:
        return value, {}
    digest = value["bound_creature_digest"]
    if (type(digest) is not str or len(digest) != 64
            or any(c not in "0123456789abcdef" for c in digest)):
        raise AffectedPermanentSetError("Invalid creature membership digest")
    ordinary = {key: field for key, field in value.items() if key != "bound_creature_digest"}
    if ordinary != AffectedPermanentSetSpec(_CREATURE_QUERY).to_dict():
        raise AffectedPermanentSetError("Only the unqualified creature set can carry a sector digest")
    return ordinary, {"bound_creature_digest": digest}


def _bound_rows(rows, selected):
    matches = tuple(row for row in rows
                    if (row.object_id, row.logical_object_id, row.ref) in selected)
    identities = frozenset((row.object_id, row.logical_object_id, row.ref) for row in matches)
    if identities != selected or len(matches) != len(identities):
        raise AffectedPermanentSetError("Bound creature membership changed")
    return matches


KICKED_ENTRY_DESTRUCTION_FIELD = "kicked_entry_destruction"
KICKED_ENTRY_DESTRUCTION_CAPABILITIES = ("trigger.entry.fixed_kicked_result", "permanent.destroy.fixed_set")


class KickedEntryDestructionScope(str, Enum):
    LANDS = "lands"
    OTHER_CREATURES = "other creatures"


@dataclass(frozen=True, slots=True)
class KickedEntryDestructionSpec:
    scope: KickedEntryDestructionScope

    def __post_init__(self) -> None:
        if not isinstance(self.scope, KickedEntryDestructionScope):
            raise AffectedPermanentSetError("Kicked entry requires its closed destruction subject")

    def effect(self) -> dict[str, Any]:
        source = "$source.zone_object"
        return {
            "op": "destroy_all",
            "source": source,
            "set": self.affected_set(kicked=False, source_ref=source).to_dict(),
            KICKED_ENTRY_DESTRUCTION_FIELD: 1,
        }

    @classmethod
    def from_effect(cls, effect: Mapping[str, Any]) -> "KickedEntryDestructionSpec":
        from .replacement.immutable import thaw_value

        if not isinstance(effect, Mapping):
            raise AffectedPermanentSetError("Kicked entry destruction requires a typed effect")
        version = effect.get(KICKED_ENTRY_DESTRUCTION_FIELD)
        if type(version) is not int or version != 1:
            raise AffectedPermanentSetError("Kicked entry destruction requires its exact descriptor version")
        baseline = AffectedPermanentSetSpec.from_dict(effect.get("set"))
        if not isinstance(baseline, AffectedPermanentSetSpec):
            raise AffectedPermanentSetError("Kicked entry destruction requires its own battlefield set")
        scope = KickedEntryDestructionScope.OTHER_CREATURES if baseline.exclude_source else KickedEntryDestructionScope.LANDS
        spec = cls(scope)
        if thaw_value(effect) != spec.effect():
            raise AffectedPermanentSetError("Kicked entry destruction requires its exact ordinary set and entering source")
        return spec

    def affected_set(self, *, kicked: bool, source_ref: str | None) -> AffectedPermanentSetSpec:
        other_creatures = self.scope is KickedEntryDestructionScope.OTHER_CREATURES
        return AffectedPermanentSetSpec(
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature" if other_creatures else "land",)),
            controller_relation=PermanentControllerRelation.ANY if kicked else PermanentControllerRelation.ACTOR,
            exclude_source=other_creatures and source_ref is not None,
        )


def defending_player_creature_untap_effect(
    player: str = DEFENDING_PLAYER_REFERENCE, source: str | None = "$source",
) -> dict[str, Any]:
    group = AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        controller_relation=PermanentControllerRelation.TARGET_PLAYER,
        target_controller=player,
    )
    return {
        "op": "set_public_tap_state",
        "source": source,
        "set": group.to_dict(),
        "tapped": False,
        DEFENDING_PLAYER_UNTAP_SET_FIELD: 1,
    }


def decode_defending_player_creature_untap(effect: Mapping[str, Any], *, resolved: bool = False) -> AffectedPermanentSetSpec:
    subject = effect.get("set")
    player = subject.get("target_controller") if isinstance(subject, Mapping) else None
    source = effect.get("source")
    if resolved:
        if (type(player) is not str or not player or player.startswith("$")
                or source is not None and (type(source) is not str or not source or source.startswith("$"))):
            raise AffectedPermanentSetError("Defending-player untap requires its bound attack recipient")
    elif player != DEFENDING_PLAYER_REFERENCE or source != "$source":
        raise AffectedPermanentSetError("Defending-player untap requires the symbolic defender of its attack")
    if (type(effect.get(DEFENDING_PLAYER_UNTAP_SET_FIELD)) is not int or effect.get("tapped") is not False
            or effect != defending_player_creature_untap_effect(player, source)):
        raise AffectedPermanentSetError("Defending-player untap requires the complete current creature set")
    return AffectedPermanentSetSpec.from_dict(subject)


def combat_player_land_tap_effect(
    player: str = COMBAT_DAMAGE_PLAYER_REFERENCE, source: str | None = "$source",
) -> dict[str, Any]:
    group = AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
        controller_relation=PermanentControllerRelation.TARGET_PLAYER,
        target_controller=player,
    )
    return {
        "op": "set_public_tap_state", "source": source, "set": group.to_dict(),
        "tapped": True, COMBAT_PLAYER_LAND_TAP_FIELD: 1,
    }


def fixed_controller_land_untap_effect() -> dict[str, Any]:
    group = AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
        controller_relation=PermanentControllerRelation.ACTOR,
    )
    return {"op": "set_public_tap_state", "source": "$source", "set": group.to_dict(), "tapped": False}


def decode_combat_player_land_tap(effect: Mapping[str, Any], *, resolved: bool = False) -> AffectedPermanentSetSpec:
    raw_set = effect.get("set")
    player = raw_set.get("target_controller") if isinstance(raw_set, Mapping) else None
    source = effect.get("source")
    if resolved:
        if (type(player) is not str or not player or player.startswith("$")
                or source is not None and (type(source) is not str or not source or source.startswith("$"))):
            raise AffectedPermanentSetError("Land tap requires its bound combat damage recipient")
    elif player != COMBAT_DAMAGE_PLAYER_REFERENCE or source != "$source":
        raise AffectedPermanentSetError("Land tap requires the original combat damage recipient")
    if (type(effect.get(COMBAT_PLAYER_LAND_TAP_FIELD)) is not int
            or effect.get("tapped") is not True
            or FrozenMap(effect) != FrozenMap(combat_player_land_tap_effect(player, source))):
        raise AffectedPermanentSetError("Combat damage land tap requires its complete current land set")
    return AffectedPermanentSetSpec.from_dict(raw_set)


def target_player_creature_snapshot_target_schema() -> dict[str, Any]:
    return {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "any"}


def target_player_creature_snapshot_spec(player: str) -> AffectedPermanentSetSpec:
    return AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
        controller_relation=PermanentControllerRelation.TARGET_PLAYER,
        target_controller=player,
    )


def decode_target_player_creature_untap_snapshot(
    effect: Mapping[str, Any], *, resolved: bool = False,
) -> AffectedPermanentSetSpec:
    raw_set = effect.get("set")
    player = raw_set.get("target_controller") if isinstance(raw_set, Mapping) else None
    source = effect.get("source")
    if resolved:
        if (
            type(player) is not str or not player or player.startswith("$")
            or source is not None and (type(source) is not str or not source or source.startswith("$"))
        ):
            raise AffectedPermanentSetError("Creature-set restraint requires its resolved player target")
    elif player != "$target.0" or source != "$source":
        raise AffectedPermanentSetError("Creature-set restraint requires the originally targeted player")
    spec = target_player_creature_snapshot_spec(player)
    expected = {
        "op": "set_public_tap_state", "source": source, "set": spec.to_dict(),
        "tapped": True, TARGET_PLAYER_CREATURE_UNTAP_SNAPSHOT_FIELD: 1,
    }
    if (
        FrozenMap(effect) != FrozenMap(expected)
        or type(effect[TARGET_PLAYER_CREATURE_UNTAP_SNAPSHOT_FIELD]) is not int
        or effect["tapped"] is not True
    ):
        raise AffectedPermanentSetError("Creature-set restraint follows the complete original tapped set")
    return spec


def target_unspent_mana_target_schema() -> dict[str, Any]:
    return {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "any"}


def target_opponent_nonland_snapshot_target_schema() -> dict[str, Any]:
    return {**target_player_creature_snapshot_target_schema(), "player_relation": "opponent"}


def target_opponent_nonland_snapshot_spec(player: str) -> AffectedPermanentSetSpec:
    return AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), excluded_types=("land",)),
        controller_relation=PermanentControllerRelation.TARGET_PLAYER,
        target_controller=player,
    )


def decode_target_opponent_nonland_untap_snapshot(
    effect: Mapping[str, Any], *, resolved: bool = False,
) -> AffectedPermanentSetSpec:
    raw_set = effect.get("set")
    player = raw_set.get("target_controller") if isinstance(raw_set, Mapping) else None
    source = effect.get("source")
    if resolved:
        if (type(player) is not str or not player or player.startswith("$")
                or source is not None and (type(source) is not str or not source or source.startswith("$"))):
            raise AffectedPermanentSetError("Nonland restraint requires its resolved opponent target")
    elif (player, source) != ("$target.0", "$source"):
        raise AffectedPermanentSetError("Nonland restraint requires its original announced opponent")
    spec = target_opponent_nonland_snapshot_spec(player)
    expected = {
        "op":"set_public_tap_state", "source":source, "set":spec.to_dict(),
        "tapped":True, TARGET_OPPONENT_NONLAND_UNTAP_SNAPSHOT_FIELD:1,
    }
    if (FrozenMap(effect) != FrozenMap(expected)
            or type(effect.get(TARGET_OPPONENT_NONLAND_UNTAP_SNAPSHOT_FIELD)) is not int):
        raise AffectedPermanentSetError("Nonland restraint follows only the original tapped permanent set")
    return spec


_UNTARGETED_CONTROLLER_UNTAP_NOUNS: dict[str, str] = {
    "creature": "creatures",
    "artifact": "artifacts",
    "enchantment": "enchantments",
    "land": "lands",
    "planeswalker": "planeswalkers",
    "battle": "battles",
}


def untargeted_controller_untap_snapshot_noun(query: ObjectQuerySpec) -> str | None:
    if (
        not isinstance(query, ObjectQuerySpec)
        or query.zones != ("battlefield",)
        or len(query.types_all) != 1
        or query.types_any
        or query.excluded_types
        or query.subtypes_all
        or query.subtypes_any
        or query.excluded_subtypes
        or query.any_of
        or query.owner is not None
        or query.controller is not None
        or query.include_phased_out
        or query.known_to_actor is not None
        or query.exclude_ref is not None
    ):
        return None
    return _UNTARGETED_CONTROLLER_UNTAP_NOUNS.get(query.types_all[0])


def untargeted_controller_untap_snapshot_spec_valid(spec: AffectedPermanentSetSpec) -> bool:
    return (
        type(spec) is AffectedPermanentSetSpec
        and spec.controller_relation is PermanentControllerRelation.ANY
        and spec.target_controller is None
        and not spec.exclude_source
        and spec.mana_value_filter is None
        and spec.missing_color_version is None
        and spec.random_survivor is None
        and untargeted_controller_untap_snapshot_noun(spec.query) is not None
    )


def decode_untargeted_controller_untap_snapshot(
    effect: Mapping[str, Any], *, resolved: bool = False,
) -> AffectedPermanentSetSpec:
    source = effect.get("source")
    if resolved:
        if source is not None and (type(source) is not str or not source or source.startswith("$")):
            raise AffectedPermanentSetError("Controller untap restraint requires a resolved or empty source")
    elif source != "$source":
        raise AffectedPermanentSetError("Controller untap restraint requires the symbolic source")
    spec = AffectedPermanentSetSpec.from_dict(effect.get("set"))
    if not untargeted_controller_untap_snapshot_spec_valid(spec):
        raise AffectedPermanentSetError(
            "Controller untap restraint requires a closed untargeted typed permanent set"
        )
    expected = {
        "op": "set_public_tap_state",
        "source": source,
        "set": spec.to_dict(),
        "tapped": True,
        UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD: 1,
    }
    if (
        FrozenMap(effect) != FrozenMap(expected)
        or type(effect.get(UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD)) is not int
        or effect.get("tapped") is not True
    ):
        raise AffectedPermanentSetError("Controller untap restraint follows only the complete original tapped set")
    return spec


def target_unspent_mana_tap_spec(player: str) -> AffectedPermanentSetSpec:
    return AffectedPermanentSetSpec(
        query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",)),
        controller_relation=PermanentControllerRelation.TARGET_PLAYER,
        target_controller=player,
    )


def decode_target_unspent_mana_tap(effect: Mapping[str, Any], *, resolved: bool = False) -> AffectedPermanentSetSpec:
    raw_set = effect.get("set")
    player = raw_set.get("target_controller") if isinstance(raw_set, Mapping) else None
    source = effect.get("source")
    if resolved:
        if (type(player) is not str or not player or player.startswith("$")
                or source is not None and (type(source) is not str or not source or source.startswith("$"))):
            raise AffectedPermanentSetError("Land tap and unspent mana loss require the resolved player target")
    elif player != "$target.0" or source != "$source":
        raise AffectedPermanentSetError("Land tap and unspent mana loss require the original player target")
    spec = target_unspent_mana_tap_spec(player)
    expected = {"op": "set_public_tap_state", "source": source, "set": spec.to_dict(),
                "tapped": True, TARGET_UNSPENT_MANA_FIELD: 1}
    if (FrozenMap(effect) != FrozenMap(expected) or type(effect[TARGET_UNSPENT_MANA_FIELD]) is not int
            or effect["tapped"] is not True):
        raise AffectedPermanentSetError("The target loses unspent mana only with its exact current land tap")
    return spec


def select_affected_permanents(
    rows: Iterable[ObjectQueryResult],
    spec: AffectedPermanentSetSpec,
    *,
    actor: str,
    active_seats: Iterable[str],
    apnap_order: Iterable[str],
    source_ref: str | None = None,
    reached_seats: tuple[str, ...] | None = None,
) -> tuple[ObjectQueryResult, ...]:
    """Select and canonically APNAP-order one immutable public set."""

    if not isinstance(spec, AffectedPermanentSetSpec):
        raise AffectedPermanentSetError(
            "Affected permanent selection requires a typed set"
        )
    if isinstance(spec, BoundCreatureSet):
        # Run the existing public selector, including native acceleration and
        # APNAP ordering, before narrowing to exact server-derived identities.
        ordinary = AffectedPermanentSetSpec(
            query=spec.query, controller_relation=spec.controller_relation
        )
        eligible = select_affected_permanents(
            rows, ordinary, actor=actor, active_seats=active_seats,
            apnap_order=apnap_order, source_ref=source_ref, reached_seats=reached_seats,
        )
        return _bound_rows(eligible, spec.selected)
    _nonempty(actor, field="Affected permanent actor")
    active = active_seats if type(active_seats) is tuple else tuple(active_seats)
    order = apnap_order if type(apnap_order) is tuple else tuple(apnap_order)
    if (
        actor not in active
        or len(active) != len(set(active))
        or len(order) != len(active)
        or set(order) != set(active)
    ):
        raise AffectedPermanentSetError(
            "Affected permanent selection requires a complete APNAP view"
        )
    if spec.exclude_source:
        _nonempty(source_ref, field="Affected permanent source")
    if spec.mana_value_filter is not None:
        try:spec.mana_value_filter.resolved_value
        except ValueError as exc:raise AffectedPermanentSetError(str(exc)) from exc
    if reached_seats is not None and (
        type(reached_seats) is not tuple or actor not in reached_seats
        or any(type(seat) is not str or not seat for seat in reached_seats)
        or len(set(reached_seats)) != len(reached_seats)
    ):
        raise AffectedPermanentSetError("Invalid effect controller reach")
    candidates = rows if type(rows) is tuple else tuple(rows)
    native_selected = _try_native_select_affected(
        candidates, spec, actor=actor, active=active, order=order,
        source_ref=source_ref, reached_seats=reached_seats,
    )
    if native_selected is not None:
        return native_selected
    order_index = {seat: index for index, seat in enumerate(order)}
    if reached_seats is not None:
        if any(row.zone == "battlefield" and row.controller not in order_index for row in candidates):
            raise AffectedPermanentSetError("Unknown permanent controller")
        candidates = tuple(row for row in candidates if row.zone != "battlefield" or in_scope(row, reached_seats))
    selected = query_objects(candidates, spec.query)
    if spec.missing_color_version is not None:
        selected = tuple(
            row
            for row in selected
            if _quorune_rules_native.native_creature_missing_a_color(row.colors)
        )
    from .attachment_destruction_model import AttachmentDestructionSetSpec, select_attachment_destruction_rows
    if isinstance(spec, AttachmentDestructionSetSpec):
        selected = select_attachment_destruction_rows(selected, spec, actor=actor)
    if spec.mana_value_filter is not None:
        selected=tuple(row for row in selected if spec.mana_value_filter.matches(row.mana_value))
    from .rules.qualified_destruction import CombatDamagedControllerDestructionSpec

    if isinstance(spec, CombatDamagedControllerDestructionSpec):
        if spec.controllers is None or not set(spec.controllers) <= set(active):
            raise AffectedPermanentSetError("Combat damage destruction requires its bound current player set")
        selected = tuple(row for row in selected if row.controller in spec.controllers)
    if spec.controller_relation is PermanentControllerRelation.ACTOR:
        selected = tuple(row for row in selected if row.controller == actor)
    elif spec.controller_relation is PermanentControllerRelation.OPPONENTS:
        selected = tuple(row for row in selected if row.controller != actor)
    elif spec.controller_relation is PermanentControllerRelation.TARGET_PLAYER:
        if spec.target_controller not in active:
            raise AffectedPermanentSetError(
                "Affected permanent target controller is no longer active"
            )
        selected = tuple(
            row for row in selected if row.controller == spec.target_controller
        )
    if spec.exclude_source:
        selected = tuple(row for row in selected if row.ref != source_ref)
    if any(
        row.controller not in order_index
        or not row.ref
        or not row.object_id
        or not row.logical_object_id
        for row in selected
    ):
        raise AffectedPermanentSetError(
            "Affected permanent query returned an invalid public identity"
        )
    if spec.random_survivor is not None:
        if spec.random_survivor not in {row.object_id for row in selected} and (
                selected or spec.random_survivor != "$empty"):
            raise AffectedPermanentSetError("The random survivor must be chosen at resolution")
        selected = tuple(row for row in selected if row.object_id != spec.random_survivor)
    deduplicated: dict[str, ObjectQueryResult] = {}
    for row in selected:
        previous = deduplicated.get(row.logical_object_id)
        if previous is not None and previous.object_id != row.object_id:
            raise AffectedPermanentSetError(
                "Affected permanent query repeated one logical object"
            )
        deduplicated[row.logical_object_id] = row
    return tuple(
        sorted(
            deduplicated.values(),
            key=lambda row: (
                order_index[row.controller],
                row.logical_object_id,
                row.object_id,
                row.ref,
            ),
        )
    )


def _try_native_select_affected(
    candidates: tuple[ObjectQueryResult, ...],
    spec: AffectedPermanentSetSpec,
    *,
    actor: str,
    active: tuple[str, ...],
    order: tuple[str, ...],
    source_ref: str | None,
    reached_seats: tuple[str, ...] | None,
) -> tuple[ObjectQueryResult, ...] | None:
    if not (
        type(spec) is AffectedPermanentSetSpec
        and len(candidates) >= _MIN_NATIVE_ROWS
        and type(spec.controller_relation) is PermanentControllerRelation
        and (reached_seats is None or in_scope is _STOCK_IN_SCOPE)
        and (source_ref is None or type(source_ref) is str)
        and (spec.target_controller is None or type(spec.target_controller) is str)
        and (spec.random_survivor is None or type(spec.random_survivor) is str)
        and type(spec.exclude_source) is bool
        and standard_object_matchers_active()
        and _quorune_rules_native is not None
    ):
        return None
    mv_filter = spec.mana_value_filter
    mv_arg = None
    if mv_filter is not None:
        if not (
            type(mv_filter) is ManaValueFilter
            and ManaValueFilter.matches is _STOCK_MANA_VALUE_MATCHES
            and type(mv_filter.comparison) is ManaValueComparison
            and type(mv_filter.value) is int
            and 0 <= mv_filter.value < _EXACT_INT_LIMIT
        ):
            return None
        mv_arg = (_MANA_VALUE_CMP_CODES[mv_filter.comparison], mv_filter.value)
    validated = _validate_native_query_spec(spec.query)
    if validated is None or validated[0]:
        return None
    need_state, need_counters = validated[1], validated[2]
    relation_code = _CONTROLLER_RELATION_CODES[spec.controller_relation]
    try:
        plan = _native_query_plan(spec.query)
        indices = _quorune_rules_native.select_affected_positions(
            candidates,
            ObjectQueryResult,
            plan,
            actor,
            active,
            order,
            relation_code,
            spec.target_controller,
            spec.exclude_source,
            source_ref,
            mv_arg,
            spec.missing_color_version is not None,
            spec.random_survivor,
            reached_seats,
            FrozenMap if (need_state or need_counters) else None,
        )
    except (TypeError, ValueError, UnicodeError, OverflowError) as exc:
        if type(exc) is AffectedPermanentSetError or (
            type(exc) is ValueError
            and str(exc) == "Mana-value facts must be finite nonnegative numbers"
        ):
            raise
        return None
    return tuple(candidates[index] for index in indices) if indices is not None else None


__all__ = [
    "AffectedPermanentSetError",
    "AffectedPermanentSetSpec",
    "PermanentControllerRelation",
    "select_affected_permanents",
]
