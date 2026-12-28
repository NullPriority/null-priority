from __future__ import annotations

from .permanent_event_state_model import (
    ABOVE_BASE_POWER_FIELD, CREATURE_TOKEN_DAMAGE_FIELD, SOURCE_ANY_COUNTER_FIELD,
    SOURCE_PLUS_ONE_COUNTER_FIELD, PermanentEventState, permanent_state_from_damage_context,
)

from dataclasses import dataclass
from math import isfinite
from typing import Any, Iterable, Mapping
from .ability_source_information import PUBLIC_SOURCE_NAME_ZONES
from .commander_damage_identity_model import PhysicalCommanderDamageIdentities

from .ability_fragments import (
    AbilityFragmentError,
    TOXIC_ABILITY_FRAGMENT_KIND,
    canonical_ability_fragments,
    toxic_specs,
)


class DamageError(ValueError):
    """A represented damage proposal cannot be resolved exactly."""


def validate_damage_event_source_state(event):
    if event.source_permanent_state is not None and not isinstance(event.source_permanent_state, PermanentEventState):
        raise ValueError("Damage source permanent state must be typed")
    for present in (event.source_had_plus_one_counter, event.source_had_any_counter, event.source_power_above_base):
        if present is not None and (
            type(present) is not bool or not event.combat or event.source_zone != "battlefield"
            or "creature" not in event.source_types
        ):
            raise DamageError("Source power and counter facts require a sealed combat creature")
    if event.source_is_creature_token is not None and (
        type(event.source_is_creature_token) is not bool or not event.combat
        or event.source_zone != "battlefield" or "creature" not in event.source_types
    ):
        raise DamageError("Token status requires the sealed combat creature")
    if event.source_combat_power is not None and (
        type(event.source_combat_power) is not int or not event.combat
        or event.source_zone != "battlefield" or "creature" not in event.source_types
    ):
        raise DamageError("Combat power requires a sealed battlefield creature")
    identities = event.source_physical_commander_identities
    if identities is not None:
        if not isinstance(identities, PhysicalCommanderDamageIdentities):
            raise ValueError("Physical commander damage identities must be typed")
        identities.validate_source(
            is_commander=event.source_is_commander,
            designation_id=event.source_commander_designation_id, oracle_id=event.source_oracle_id,
        )


def damage_source_state_from_context(payload):
    fields = {"source_permanent_state": permanent_state_from_damage_context(payload)}
    for field in (SOURCE_PLUS_ONE_COUNTER_FIELD, SOURCE_ANY_COUNTER_FIELD, ABOVE_BASE_POWER_FIELD,
                  CREATURE_TOKEN_DAMAGE_FIELD):
        if field in payload:
            value = payload[field]
            if type(value) is not bool:
                raise DamageError("Committed combat source facts must be exact booleans")
            fields[field] = value
    if "source_combat_power" in payload:
        power = payload["source_combat_power"]
        if type(power) is not int:
            raise DamageError("Committed combat power must be an exact effective characteristic")
        fields["source_combat_power"] = power
    return fields


DAMAGE_PREVENTION_RESULT_VERSION_FIELD = "damage_prevention_result_version"


def read_damage_prevention_result_version(data: Mapping[str, Any]) -> int | None:
    if DAMAGE_PREVENTION_RESULT_VERSION_FIELD not in data:
        return None
    version = data[DAMAGE_PREVENTION_RESULT_VERSION_FIELD]
    if type(version) is not int or version != 1:
        raise ValueError("Unsupported damage prevention result version")
    return version


_EXILE_ZONE = "".join(("ex", "ile"))
REPRESENTED_DAMAGE_SOURCE_ZONES = (
    "battlefield",
    "command",
    _EXILE_ZONE,
    "graveyard",
    "stack",
)


def normalized_damage_keywords(values: Iterable[Any]) -> tuple[str, ...]:
    return tuple(
        sorted(
            {
                " ".join(str(value).casefold().split())
                for value in values
                if str(value).strip()
            }
        )
    )


def represented_toxic_value(
    data: Mapping[str, Any],
    *,
    temporary_keywords: Iterable[Any] = (),
) -> int | None:
    """Return the typed CR 702.164 value for a represented damage source."""

    normalized = {
        " ".join(str(value).casefold().split())
        for value in data.get("keywords", ())
        if str(value).strip()
    }
    try:
        printed = toxic_specs(
            canonical_ability_fragments(data.get("ability_fragments", ()))
        )
    except AbilityFragmentError as exc:
        raise DamageError(str(exc)) from exc
    values = [spec.value for spec in printed]
    unresolved_temporary = False
    for value in temporary_keywords:
        keyword = " ".join(str(value).casefold().split())
        if keyword == TOXIC_ABILITY_FRAGMENT_KIND:
            unresolved_temporary = True
            continue
        prefix, separator, amount = keyword.partition(" ")
        if prefix != TOXIC_ABILITY_FRAGMENT_KIND or not separator:
            continue
        if not amount.isdigit() or int(amount) <= 0:
            unresolved_temporary = True
            continue
        values.append(int(amount))
    has_toxic = (
        TOXIC_ABILITY_FRAGMENT_KIND in normalized
        or any(
            value.startswith(f"{TOXIC_ABILITY_FRAGMENT_KIND} ")
            for value in normalized
        )
        or bool(printed)
        or bool(values)
    )
    if not has_toxic:
        return 0
    if unresolved_temporary or not values:
        return None
    return sum(values)


@dataclass(frozen=True, slots=True)
class DamageSourceSnapshot:
    """Immutable last-known source facts pinned before damage transforms."""

    ref: str
    object_id: str
    logical_object_id: str
    controller: str
    owner: str
    zone: str = "unknown"
    oracle_id: str | None = None
    commander_designation_id: str | None = None
    types: tuple[str, ...] = ()
    subtypes: tuple[str, ...] = ()
    supertypes: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    mana_value: float | None = None
    is_commander: bool = False
    toxic_value: int | None = 0
    scope_facts: tuple[str,...] = ()
    combat_partners: tuple[str,...] = ()
    physical_commander_identities: PhysicalCommanderDamageIdentities | None = None
    permanent_state: PermanentEventState | None = None
    had_plus_one_counter: bool | None = None
    had_any_counter: bool | None = None
    power_above_base: bool | None = None
    is_creature_token: bool | None = None
    name: str | None = None

    def __post_init__(self) -> None:
        if self.name is not None and (
            type(self.name) is not str or self.zone not in PUBLIC_SOURCE_NAME_ZONES
        ):
            raise DamageError("Damage source name requires public characteristics")
        for present in (self.had_plus_one_counter, self.had_any_counter, self.power_above_base):
            if present is not None and (
                type(present) is not bool or self.zone != "battlefield" or "creature" not in self.types
            ):
                raise DamageError("Source power and counter facts require a sealed battlefield creature")
        if self.is_creature_token is not None and (
            type(self.is_creature_token) is not bool or self.zone != "battlefield" or "creature" not in self.types
        ):
            raise DamageError("Token status requires the sealed battlefield creature")
        if self.permanent_state is not None and not isinstance(self.permanent_state,PermanentEventState):
            raise DamageError('Damage source permanent state must be typed or absent')
        if self.physical_commander_identities is not None:
            if not isinstance(self.physical_commander_identities,PhysicalCommanderDamageIdentities):
                raise DamageError('Physical commander source identities must be typed')
            try:self.physical_commander_identities.validate_source(is_commander=self.is_commander,
                designation_id=self.commander_designation_id,oracle_id=self.oracle_id)
            except ValueError as exc:raise DamageError(str(exc)) from exc
        from .damage_scope_facts import canonical_damage_scope_facts,canonical_damage_partner_identities
        object.__setattr__(self,'scope_facts',canonical_damage_scope_facts(self.scope_facts))
        object.__setattr__(self,'combat_partners',canonical_damage_partner_identities(self.combat_partners))
        if not all(
            (
                self.ref,
                self.object_id,
                self.logical_object_id,
                self.controller,
                self.owner,
            )
        ):
            raise DamageError(
                "Damage sources require stable identity and controller facts"
            )
        if self.toxic_value is not None and (
            type(self.toxic_value) is not int or self.toxic_value < 0
        ):
            raise DamageError(
                "A known total toxic value must be a nonnegative integer"
            )
        if self.mana_value is not None:
            if (
                type(self.mana_value) not in {int, float}
                or self.mana_value < 0
                or not isfinite(self.mana_value)
            ):
                raise DamageError(
                    "A known source mana value must be nonnegative"
                )
            object.__setattr__(self, "mana_value", float(self.mana_value))
        if self.commander_designation_id is not None and not self.is_commander:
            raise DamageError(
                "Only a commander source may carry a designation identity"
            )
        for field in (
            "types",
            "subtypes",
            "supertypes",
            "colors",
            "keywords",
        ):
            raw = getattr(self, field)
            if not isinstance(raw, (list, tuple)) or any(
                type(value) is not str or not value for value in raw
            ):
                raise DamageError(f"Damage source {field} are malformed")
            object.__setattr__(self, field, tuple(sorted(set(raw))))

    @property
    def characteristics_known(self) -> bool:
        """The compatibility source in source_snapshot carries identity only."""
        return self.zone != "unknown" or self.object_id != f"unrepresented:{self.ref}"

    @property
    def identity_key(self) -> str:
        from .object_query import ObjectDescription, ObjectQuerySpec
        captured = ObjectDescription.for_source(ObjectQuerySpec(), self).source
        return f"{captured.logical_object_id}|{self.zone}"

    def to_dict(self) -> dict[str, object]:
        return {
            **({"name": self.name} if self.name is not None else {}),
            **({"had_plus_one_counter": self.had_plus_one_counter} if self.had_plus_one_counter is not None else {}),
            **({"had_any_counter": self.had_any_counter} if self.had_any_counter is not None else {}),
            **({"power_above_base": self.power_above_base} if self.power_above_base is not None else {}),
            **({"is_creature_token": self.is_creature_token} if self.is_creature_token is not None else {}),
            **({'permanent_state':self.permanent_state.to_dict()} if self.permanent_state is not None else {}),
            **({'physical_commander_identities':self.physical_commander_identities.to_dict()}
               if self.physical_commander_identities is not None else {}),
            **({'scope_facts':list(self.scope_facts)} if self.scope_facts else {}),
            **({'combat_partners':list(self.combat_partners)} if self.combat_partners else {}),
            "ref": self.ref,
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "controller": self.controller,
            "owner": self.owner,
            "zone": self.zone,
            "oracle_id": self.oracle_id,
            "commander_designation_id": self.commander_designation_id,
            "types": list(self.types),
            "subtypes": list(self.subtypes),
            "supertypes": list(self.supertypes),
            "colors": list(self.colors),
            "keywords": list(self.keywords),
            "mana_value": self.mana_value,
            "is_commander": self.is_commander,
            "toxic_value": self.toxic_value,
        }

    @classmethod
    def from_dict(cls, value: object) -> "DamageSourceSnapshot":
        if not isinstance(value, dict):
            raise DamageError("Damage source snapshot must be an object")
        expected = {
            "ref",
            "object_id",
            "logical_object_id",
            "controller",
            "owner",
            "zone",
            "oracle_id",
            "commander_designation_id",
            "types",
            "subtypes",
            "supertypes",
            "colors",
            "keywords",
            "mana_value",
            "is_commander",
            "toxic_value",
        }
        if "name" in value:
            if type(value["name"]) is not str or "mana_value" not in value:
                raise DamageError("Damage source snapshot name is malformed")
            expected.add("name")
        legacy_expected = expected - {"mana_value"}
        if frozenset(set(value)-{'scope_facts','combat_partners','physical_commander_identities','permanent_state',
                                 'had_plus_one_counter','had_any_counter','power_above_base','is_creature_token'}) not in {
            frozenset(expected),
            frozenset(legacy_expected),
        }:
            raise DamageError("Damage source snapshot fields are malformed")

        def strings(field: str) -> tuple[str, ...]:
            raw = value[field]
            if not isinstance(raw, list) or any(
                type(item) is not str or not item for item in raw
            ):
                raise DamageError(
                    f"Damage source snapshot {field} are malformed"
                )
            return tuple(raw)

        for field in (
            "ref",
            "object_id",
            "logical_object_id",
            "controller",
            "owner",
            "zone",
        ):
            if type(value[field]) is not str:
                raise DamageError("Damage source snapshot identity is malformed")
        for field in ("oracle_id", "commander_designation_id"):
            if value[field] is not None and type(value[field]) is not str:
                raise DamageError("Damage source snapshot identity is malformed")
        for field in ("had_plus_one_counter", "had_any_counter", "power_above_base"):
            if field in value and type(value[field]) is not bool:
                raise DamageError("Damage source power and counter facts must be exact booleans")
        if "is_creature_token" in value and type(value["is_creature_token"]) is not bool:
            raise DamageError("Damage source token status must be an exact boolean")
        if type(value["is_commander"]) is not bool:
            raise DamageError("Damage source commander flag is malformed")
        try:
            physical=(PhysicalCommanderDamageIdentities.from_dict(value['physical_commander_identities'])
                if 'physical_commander_identities' in value else None)
            permanent=(PermanentEventState.from_dict(value['permanent_state']) if 'permanent_state' in value else None)
        except (ValueError,TypeError) as exc:raise DamageError(str(exc)) from exc
        return cls(
            name=value.get("name"),
            had_plus_one_counter=value.get("had_plus_one_counter"),
            had_any_counter=value.get("had_any_counter"),
            power_above_base=value.get("power_above_base"),
            is_creature_token=value.get("is_creature_token"),
            permanent_state=permanent,
            physical_commander_identities=physical,
            scope_facts=value.get('scope_facts',()),
            combat_partners=value.get('combat_partners',()),
            ref=value["ref"],
            object_id=value["object_id"],
            logical_object_id=value["logical_object_id"],
            controller=value["controller"],
            owner=value["owner"],
            zone=value["zone"],
            oracle_id=value["oracle_id"],
            commander_designation_id=value["commander_designation_id"],
            types=strings("types"),
            subtypes=strings("subtypes"),
            supertypes=strings("supertypes"),
            colors=strings("colors"),
            keywords=strings("keywords"),
            mana_value=value.get("mana_value"),
            is_commander=value["is_commander"],
            toxic_value=value["toxic_value"],
        )


__all__ = [
    "DamageError",
    "DamageSourceSnapshot",
    "represented_toxic_value",
]
