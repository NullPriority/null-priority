from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from typing import Any, Iterable, Mapping

from ..mana_value_limit import ManaValueLimitSpec
from ..util import stable_json


SPELL_CAST_KEYWORD_CAPABILITY = "trigger.event.spell_cast_keyword"
CAST_SPELL_KEYWORDS = frozenset({"flying"})
SOURCE_POWER_CAST_FIELD = "opposing_noncreature_cast_below_source_power"
SOURCE_POWER_CAST_CAPABILITY = "trigger.condition.cast_mana_value_below_source_power"
SOURCE_POWER_CAST_CAPABILITIES = (
    "trigger.event.normalized_spell_cast",
    SOURCE_POWER_CAST_CAPABILITY,
)
CREATURE_GROWTH_CAST_FIELD = "controller_cast_creature_with_power_five"
CREATURE_GROWTH_CAST_CAPABILITY = "trigger.event.controller_creature_spell_growth"
CREATURE_GROWTH_CAST_CAPABILITIES = (
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "counter.producer.fixed_effect",
    "permanent.untap.effect",
    CREATURE_GROWTH_CAST_CAPABILITY,
)


class SpellCastEventError(ValueError):
    """A normalized spell-cast event is malformed or unsupported."""


_TURN_PHASES = frozenset(
    {"beginning", "precombat_main", "combat", "postcombat_main", "ending"}
)


def _identity(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise SpellCastEventError(f"{field} must be a nonempty string")
    return value.strip()


def _terms(
    values: Iterable[str],
    *,
    field: str,
    required: bool = False,
) -> tuple[str, ...]:
    if isinstance(values, (str, bytes)):
        raise SpellCastEventError(
            f"Spell {field} must be an iterable of strings"
        )
    normalized: set[str] = set()
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise SpellCastEventError(
                f"Spell {field} must contain nonempty strings"
            )
        normalized.add(value.strip().casefold())
    if required and not normalized:
        raise SpellCastEventError("A cast spell must have at least one card type")
    return tuple(sorted(normalized))


def _colors(values: Iterable[str]) -> tuple[str, ...]:
    if isinstance(values, (str, bytes)):
        raise SpellCastEventError("Spell colors must be an iterable of strings")
    normalized: set[str] = set()
    for value in values:
        if not isinstance(value, str) or value.strip().upper() not in "WUBRG":
            raise SpellCastEventError(
                "Spell colors must contain only W, U, B, R, or G"
            )
        normalized.add(value.strip().upper())
    return tuple(color for color in "WUBRG" if color in normalized)


def _references(values: Iterable[str], *, field: str) -> tuple[str, ...]:
    if isinstance(values, (str, bytes)):
        raise SpellCastEventError(f"Spell {field} must be an iterable of strings")
    return tuple(_identity(value, field=field) for value in values)


@dataclass(frozen=True, slots=True)
class SpellCastEvent:
    """Immutable facts captured when CR 601.2i makes a spell cast."""

    card_ref: str
    object_id: str
    logical_object_id: str
    controller: str
    origin: str
    stack_ref: str
    types: tuple[str, ...]
    subtypes: tuple[str, ...] = ()
    supertypes: tuple[str, ...] = ()
    colors: tuple[str, ...] = ()
    mana_value: float | None = None
    owner: str | None = None
    active_player: str | None = None
    caster_spell_number: int | None = None
    kicked: bool | None = None
    has_x_cost: bool | None = None
    has_adventure: bool | None = None
    keywords: tuple[str, ...] | None = None
    phase: str | None = None
    targets: tuple[str, ...] | None = None
    creature_target_controllers: tuple[str, ...] | None = None
    mana_spent_total: int | None = None
    schema_version: int = 2
    physical_card: bool | None = None

    def __post_init__(self) -> None:
        if (
            type(self.schema_version) is not int
            or self.schema_version not in {1, 2, 3, 4, 5, 6, 7, 8}
        ):
            raise SpellCastEventError(
                "Unsupported normalized spell-cast event schema version"
            )
        for field in (
            "card_ref",
            "object_id",
            "logical_object_id",
            "controller",
            "origin",
            "stack_ref",
        ):
            object.__setattr__(
                self,
                field,
                _identity(getattr(self, field), field=field),
            )
        if self.schema_version == 8:
            if type(self.physical_card) is not bool:
                raise SpellCastEventError("Version-eight cast events require a physical-card fact")
        elif self.physical_card is not None:
            raise SpellCastEventError("Prior cast events cannot carry a physical-card fact")
        if self.schema_version in {7, 8}:
            if type(self.mana_spent_total) is not int or self.mana_spent_total<0:
                raise SpellCastEventError('Version-seven cast events require actual nonnegative paid mana')
        elif self.mana_spent_total is not None:
            raise SpellCastEventError('Legacy cast events cannot carry paid-mana facts')
        object.__setattr__(
            self,
            "types",
            _terms(self.types, field="card types", required=True),
        )
        object.__setattr__(
            self,
            "subtypes",
            _terms(self.subtypes, field="subtypes"),
        )
        object.__setattr__(
            self,
            "supertypes",
            _terms(self.supertypes, field="supertypes"),
        )
        object.__setattr__(self, "colors", _colors(self.colors))
        if self.schema_version == 1 and (
            self.subtypes or self.supertypes or self.colors
        ):
            raise SpellCastEventError(
                "Legacy spell-cast events cannot carry v2 characteristics"
            )
        extended = (
            self.mana_value,
            self.owner,
            self.active_player,
            self.caster_spell_number,
            self.kicked,
            self.has_x_cost,
            self.has_adventure,
            self.keywords,
            self.phase,
            self.targets,
            self.creature_target_controllers,
        )
        if self.schema_version in {1, 2}:
            if any(value is not None for value in extended):
                raise SpellCastEventError(
                    "Legacy spell-cast events cannot carry v3 cast facts"
                )
            return
        if (
            type(self.mana_value) not in {int, float}
            or not math.isfinite(float(self.mana_value))
            or float(self.mana_value) < 0
        ):
            raise SpellCastEventError(
                "Spell mana value must be a finite nonnegative number"
            )
        object.__setattr__(self, "mana_value", float(self.mana_value))
        object.__setattr__(self, "owner", _identity(self.owner, field="owner"))
        object.__setattr__(
            self,
            "active_player",
            _identity(self.active_player, field="active_player"),
        )
        if (
            type(self.caster_spell_number) is not int
            or self.caster_spell_number <= 0
        ):
            raise SpellCastEventError(
                "Caster spell number must be a positive integer"
            )
        if any(
            type(value) is not bool
            for value in (self.kicked, self.has_x_cost, self.has_adventure)
        ):
            raise SpellCastEventError(
                "Kicked, X-cost, and Adventure cast facts must be booleans"
            )
        if self.keywords is None:
            raise SpellCastEventError(
                "Spell keywords must be present in v3 cast facts"
            )
        object.__setattr__(
            self,
            "keywords",
            _terms(self.keywords, field="keywords"),
        )
        if self.schema_version in {1, 2, 3}:
            if self.phase is not None:
                raise SpellCastEventError(
                    "Legacy cast events cannot carry a phase"
                )
        else:
            phase = _identity(self.phase, field="phase")
            if phase not in _TURN_PHASES:
                raise SpellCastEventError(
                    "Normalized spell-cast phase is unsupported"
                )
            object.__setattr__(self, "phase", phase)
        if self.schema_version in {1, 2, 3, 4}:
            if self.targets is not None:
                raise SpellCastEventError(
                    "Legacy cast events cannot carry selected targets"
                )
        else:
            if self.targets is None:
                raise SpellCastEventError(
                    "Spell targets must be present in v5 cast facts"
                )
            object.__setattr__(
                self,
                "targets",
                _references(self.targets, field="targets"),
            )

        if self.schema_version < 6:
            if self.creature_target_controllers is not None:
                raise SpellCastEventError("Legacy cast events cannot carry current creature target facts")
        else:
            if not isinstance(self.creature_target_controllers, (list, tuple)):
                raise SpellCastEventError("Version-six cast events require an array of current creature target facts")
            object.__setattr__(self, "creature_target_controllers", tuple(sorted(set(
                _references(self.creature_target_controllers, field="creature target controllers")))))

    def to_context(self) -> dict[str, Any]:
        context = {
            "schema_version": self.schema_version,
            "card": self.card_ref,
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "controller": self.controller,
            "player": self.controller,
            "from": self.origin,
            "to": "stack",
            "types": list(self.types),
            "stack": self.stack_ref,
        }
        if self.schema_version in {2, 3, 4, 5, 6, 7, 8}:
            context.update(
                {
                    "subtypes": list(self.subtypes),
                    "supertypes": list(self.supertypes),
                    "colors": list(self.colors),
                }
            )
        if self.schema_version in {3, 4, 5, 6, 7, 8}:
            context.update(
                {
                    "mana_value": self.mana_value,
                    "owner": self.owner,
                    "active_player": self.active_player,
                    "caster_spell_number": self.caster_spell_number,
                    "kicked": self.kicked,
                    "has_x_cost": self.has_x_cost,
                    "has_adventure": self.has_adventure,
                    "keywords": list(self.keywords or ()),
                    **(
                        {"phase": self.phase}
                        if self.schema_version in {4, 5, 6, 7, 8}
                        else {}
                    ),
                    **(
                        {"targets": list(self.targets or ())}
                        if self.schema_version in {5, 6, 7, 8}
                        else {}
                    ),
                }
            )
        if self.schema_version in {6,7, 8}:
            context["creature_target_controllers"] = list(self.creature_target_controllers or ())
        if self.schema_version in {7, 8}:
            context["mana_spent_total"] = self.mana_spent_total
        if self.schema_version == 8:
            context["physical_card"] = self.physical_card
        return context

    @classmethod
    def from_context(cls, value: Mapping[str, Any]) -> "SpellCastEvent":
        if not isinstance(value, Mapping):
            raise SpellCastEventError(
                "Normalized spell-cast events have a closed schema"
            )
        version = value.get("schema_version")
        expected = {
            "schema_version",
            "card",
            "object_id",
            "logical_object_id",
            "controller",
            "player",
            "from",
            "to",
            "types",
            "stack",
        }
        if version in {2, 3, 4, 5, 6, 7, 8}:
            expected.update({"subtypes", "supertypes", "colors"})
        if version in {3, 4, 5, 6, 7, 8}:
            expected.update(
                {
                    "mana_value",
                    "owner",
                    "active_player",
                    "caster_spell_number",
                    "kicked",
                    "has_x_cost",
                    "has_adventure",
                    "keywords",
                }
            )
            if version in {4, 5, 6, 7, 8}:
                expected.add("phase")
            if version in {5, 6, 7, 8}:
                expected.add("targets")
        elif version not in {1, 2}:
            raise SpellCastEventError(
                "Unsupported normalized spell-cast event schema version"
            )
        if version in {6,7, 8}:
            expected.add("creature_target_controllers")
        if version in {7, 8}:
            expected.add("mana_spent_total")
        if version == 8:
            expected.add("physical_card")
        if set(value) != expected:
            raise SpellCastEventError(
                "Normalized spell-cast events have a closed schema"
            )
        if value["player"] != value["controller"]:
            raise SpellCastEventError(
                "Spell-cast player and controller must agree"
            )
        if value["to"] != "stack":
            raise SpellCastEventError(
                "Normalized spell-cast events must describe the stack move"
            )
        arrays = {
            "types": value["types"],
            "subtypes": value.get("subtypes", ()),
            "supertypes": value.get("supertypes", ()),
            "colors": value.get("colors", ()),
            "keywords": value.get("keywords", ()),
            "targets": value.get("targets", ()),
            "creature_target_controllers": value.get("creature_target_controllers", ()),
        }
        if any(not isinstance(item, (list, tuple)) for item in arrays.values()):
            raise SpellCastEventError(
                "Spell-cast characteristics must be arrays"
            )
        return cls(
            schema_version=version,
            card_ref=value["card"],
            object_id=value["object_id"],
            logical_object_id=value["logical_object_id"],
            controller=value["controller"],
            origin=value["from"],
            stack_ref=value["stack"],
            types=tuple(arrays["types"]),
            subtypes=tuple(arrays["subtypes"]),
            supertypes=tuple(arrays["supertypes"]),
            colors=tuple(arrays["colors"]),
            mana_value=value.get("mana_value"),
            owner=value.get("owner"),
            active_player=value.get("active_player"),
            caster_spell_number=value.get("caster_spell_number"),
            kicked=value.get("kicked"),
            has_x_cost=value.get("has_x_cost"),
            has_adventure=value.get("has_adventure"),
            keywords=(
                tuple(arrays["keywords"])
                if version in {3, 4, 5, 6, 7, 8}
                else None
            ),
            phase=value.get("phase"),
            creature_target_controllers=tuple(arrays["creature_target_controllers"]) if version in {6,7, 8} else None,
            mana_spent_total=value.get('mana_spent_total'),
            physical_card=value.get("physical_card"),
            targets=(
                tuple(arrays["targets"])
                if version in {5, 6, 7, 8}
                else None
            ),
        )

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            stable_json(self.to_context()).encode("utf-8")
        ).hexdigest()


@dataclass(frozen=True, slots=True)
class SpellCopyEvent:
    """Immutable public facts captured when a spell copy is created."""

    card_ref: str
    object_id: str
    logical_object_id: str
    controller: str
    stack_ref: str
    copied_from_stack_ref: str
    types: tuple[str, ...]
    targets: tuple[str, ...] = ()
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise SpellCastEventError(
                "Unsupported normalized spell-copy event schema version"
            )
        for field in (
            "card_ref",
            "object_id",
            "logical_object_id",
            "controller",
            "stack_ref",
            "copied_from_stack_ref",
        ):
            object.__setattr__(
                self,
                field,
                _identity(getattr(self, field), field=field),
            )
        object.__setattr__(
            self,
            "types",
            _terms(self.types, field="copy card types", required=True),
        )
        object.__setattr__(
            self,
            "targets",
            _references(self.targets, field="copy targets"),
        )

    def to_context(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "card": self.card_ref,
            "object_id": self.object_id,
            "logical_object_id": self.logical_object_id,
            "controller": self.controller,
            "player": self.controller,
            "from": "stack",
            "to": "stack",
            "types": list(self.types),
            "targets": list(self.targets),
            "stack": self.stack_ref,
            "copied_from_stack": self.copied_from_stack_ref,
        }

    @classmethod
    def from_context(cls, value: Mapping[str, Any]) -> "SpellCopyEvent":
        expected = {
            "schema_version",
            "card",
            "object_id",
            "logical_object_id",
            "controller",
            "player",
            "from",
            "to",
            "types",
            "targets",
            "stack",
            "copied_from_stack",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise SpellCastEventError(
                "Normalized spell-copy events have a closed schema"
            )
        if value["player"] != value["controller"]:
            raise SpellCastEventError(
                "Spell-copy player and controller must agree"
            )
        if value["from"] != "stack" or value["to"] != "stack":
            raise SpellCastEventError(
                "Normalized spell-copy events must describe stack creation"
            )
        if not isinstance(value["types"], (list, tuple)) or not isinstance(
            value["targets"], (list, tuple)
        ):
            raise SpellCastEventError(
                "Spell-copy types and targets must be arrays"
            )
        return cls(
            schema_version=value["schema_version"],
            card_ref=value["card"],
            object_id=value["object_id"],
            logical_object_id=value["logical_object_id"],
            controller=value["controller"],
            stack_ref=value["stack"],
            copied_from_stack_ref=value["copied_from_stack"],
            types=tuple(value["types"]),
            targets=tuple(value["targets"]),
        )

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(
            stable_json(self.to_context()).encode("utf-8")
        ).hexdigest()


def cast_creature_target_controllers(host: Any, item: Any) -> tuple[str, ...]:
    """CR 115.9b: read targets still in their expected zone at cast completion."""
    controllers: set[str] = set()
    for ref in dict.fromkeys(item.targets):
        snapshot = item.context.get("target_snapshots", {}).get(ref)
        if not isinstance(snapshot, Mapping) or not host._target_identity_matches_snapshot(ref, snapshot):
            continue
        card = next((card for card in host.state.cards.values() if card.ref == ref and card.zone == "battlefield" and not card.phased_out), None)
        if card is None:
            continue
        types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
        if "creature" in types:
            controllers.add(card.controller)
    return tuple(sorted(controllers))


def spell_cast_keyword_condition_dependencies(value: Any) -> tuple[str, ...]:
    if isinstance(value, (list, tuple)):
        return tuple(sorted({cap for child in value for cap in spell_cast_keyword_condition_dependencies(child)}))
    if not isinstance(value, Mapping):
        return ()
    if value.get("field") == "keywords":
        keywords = value.get("value")
        if (set(value) != {"field", "op", "value"} or value.get("op") != "contains_any"
                or not isinstance(keywords, (list, tuple)) or len(keywords) != 1
                or type(keywords[0]) is not str or keywords[0] not in CAST_SPELL_KEYWORDS):
            raise SpellCastEventError("Spell keyword predicates require a closed cast keyword")
        return (SPELL_CAST_KEYWORD_CAPABILITY,)
    return tuple(sorted({cap for key in ("all", "any", "not")
                         for cap in spell_cast_keyword_condition_dependencies(value.get(key))}))


def _uses_spell_cast_mana_value_limit(condition):
    if isinstance(condition, (tuple, list)):
        return any(_uses_spell_cast_mana_value_limit(child) for child in condition)
    if not isinstance(condition, Mapping):
        return False
    return (
        condition.get("field") == "mana_value" and condition.get("op") == "lte"
        or any(_uses_spell_cast_mana_value_limit(condition.get(key)) for key in ("all", "any", "not"))
    )


def _validate_spell_cast_mana_value_limit(condition):
    if isinstance(condition, Mapping) and set(condition) == {"all"}:
        clauses = condition["all"]
        if (
            not isinstance(clauses, (tuple, list)) or len(clauses) != 2
            or clauses[0] != {"field": "controller", "op": "ne", "value": "$source.controller"}
        ):
            raise SpellCastEventError("Mana-value limit requires one ordinary opponent relation")
        condition = clauses[1]
    if (
        not isinstance(condition, Mapping) or set(condition) != {"field", "op", "value"}
        or (condition["field"], condition["op"]) != ("mana_value", "lte")
    ):
        raise SpellCastEventError("Mana-value limit requires its exact inclusive spell predicate")
    ManaValueLimitSpec(condition["value"])


def source_power_cast_condition() -> dict[str, Any]:
    return {"field": SOURCE_POWER_CAST_FIELD, "op": "truthy", "value": True}


def _is_source_power_cast_condition(value) -> bool:
    return value == source_power_cast_condition() and value["value"] is True


def _uses_cast_condition_field(value, field) -> bool:
    if isinstance(value, Mapping):
        return value.get("field") == field or any(
            _uses_cast_condition_field(child, field) for child in value.values()
        )
    if isinstance(value, (tuple, list)):
        return any(_uses_cast_condition_field(child, field) for child in value)
    return False


def opposing_noncreature_cast_below_source_power(host, condition, context, source) -> bool:
    """Read effective source power when the ordinary cast occurrence is discovered."""
    from ..object_query import exact_numeric_characteristic

    if not _is_source_power_cast_condition(condition):
        raise SpellCastEventError("Source-power cast conditions have a closed shape")
    cast = SpellCastEvent.from_context(context)
    if cast.mana_value is None:
        raise SpellCastEventError("Source-power comparison requires a represented stack mana value")
    if cast.controller == source.controller or "creature" in cast.types:
        return False
    if source.zone != "battlefield" or source.phased_out:
        return False
    power = exact_numeric_characteristic(source, host._effective_card_data(source), "power")
    return power is not None and cast.mana_value < power


def creature_growth_cast_condition():
    return {"field": CREATURE_GROWTH_CAST_FIELD, "op": "truthy", "value": True}


def creature_growth_cast_effects():
    return (
        {"op": "place_counters", "card": "$source.zone_object", "counter": "+1/+1",
         "amount": 1, "source": "$source"},
        {"op": "untap", "card": "$source.zone_object"},
    )


def controlled_creature_spell_power_five(host, condition, context, source):
    """Read the original spell's effective power while its cast is being dispatched."""
    from ..object_query import exact_numeric_characteristic

    if condition != creature_growth_cast_condition() or condition["value"] is not True:
        raise SpellCastEventError("Creature spell power requires its closed cast condition")
    cast = SpellCastEvent.from_context(context)
    if (source.zone != "battlefield" or source.phased_out
            or cast.controller != source.controller or "creature" not in cast.types):
        return False
    card = host.state.cards.get(cast.object_id)
    item = next((entry for entry in host.state.stack if entry.ref == cast.stack_ref), None)
    if (card is None or card.zone != "stack" or card.ref != cast.card_ref
            or card.logical_object_id != cast.logical_object_id
            or item is None or item.kind != "spell" or item.card_object_id != card.object_id
            or item.controller != cast.controller):
        raise SpellCastEventError("Creature spell power requires the original stack incarnation")
    power = exact_numeric_characteristic(card, host._effective_card_data(card), "power")
    return power is not None and power >= 5


def spell_cast_event_runtime_dependencies(program, subscriptions) -> tuple[str, ...]:
    condition = program.event_condition
    if (CREATURE_GROWTH_CAST_CAPABILITY in program.capability_dependencies
            or _uses_cast_condition_field(condition, CREATURE_GROWTH_CAST_FIELD)):
        from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from ..replacement.immutable import immutable_fingerprint

        if (subscriptions is not None or (program.event, program.active_zone) != ("spell.cast", "battlefield")
                or immutable_fingerprint(condition) != immutable_fingerprint(creature_growth_cast_condition())
                or program.target_schema is not None or program.cost_schema is not None
                or program.handlers or program.trigger_limit is not None
                or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage
                or "intervening_condition" in program.coverage
                or immutable_fingerprint(program.effects) != immutable_fingerprint(creature_growth_cast_effects())):
            raise SpellCastEventError("Creature spell growth requires its original cast and ordered source effects")
        return CREATURE_GROWTH_CAST_CAPABILITIES
    if _uses_cast_condition_field(condition, SOURCE_POWER_CAST_FIELD):
        if (subscriptions is not None or program.event != "spell.cast"
                or program.active_zone != "battlefield" or not _is_source_power_cast_condition(condition)):
            raise SpellCastEventError("Source-power comparison requires its exact battlefield cast subscription")
        return SOURCE_POWER_CAST_CAPABILITIES
    if subscriptions is None:
        if program.event != "spell.cast":
            return ()
        cast_conditions = (program.event_condition,)
    else:
        cast_conditions = tuple(child.condition for child in subscriptions.subscriptions if child.event == "spell.cast")
    if not cast_conditions:
        return ()
    keywords = spell_cast_keyword_condition_dependencies(cast_conditions)
    limits = tuple(condition for condition in cast_conditions if _uses_spell_cast_mana_value_limit(condition))
    if limits:
        if program.active_zone != "battlefield":
            raise SpellCastEventError("Mana-value limits require a battlefield source")
        for condition in limits:
            _validate_spell_cast_mana_value_limit(condition)
    if subscriptions is not None or keywords or limits:
        return ("trigger.event.normalized_spell_cast", *keywords)
    return ()


__all__ = ["SpellCastEvent", "SpellCastEventError", "SpellCopyEvent", "cast_creature_target_controllers"]
