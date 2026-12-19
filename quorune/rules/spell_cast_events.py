from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
import math
from typing import Any, Iterable, Mapping

from ..entry_designations import ENTRY_NUMBER_CAPABILITY
from ..mana_value_limit import ManaValueLimitSpec
from ..paired_kicker import (
    PAIRED_KICKER_PAID_FIELD, PAID_PAIRED_KICKER_LINKS, PAID_PAIRED_KICKER_PRICES, PairedKickerPaid,
)
from ..spell_mana_counts import TREASURE_MANA_SPENT_FIELD
from ..util import stable_json


NO_COLORED_MANA_SPENT_FIELD = "no_colored_mana_spent"
FIRST_X_COST_SPELL_FIELD = "first_x_cost_spell_this_turn"
CASTER_X_COST_SPELL_NUMBER_FIELD = "caster_x_cost_spell_number"


def condition_mentions_first_x_cost_spell(condition: Any) -> bool:
    if isinstance(condition, Mapping):
        if condition.get("field") == FIRST_X_COST_SPELL_FIELD:
            return True
        return any(condition_mentions_first_x_cost_spell(child) for child in condition.values())
    if isinstance(condition, (list, tuple)):
        return any(condition_mentions_first_x_cost_spell(child) for child in condition)
    return False


def first_x_cost_spell_this_turn_holds(host: Any, condition: Any, context: Mapping[str, Any], *, source: Any) -> bool:
    from ..turn_history import current_turn_history_events

    if (not isinstance(condition, Mapping)
            or set(condition) != {"field", "op", "value"}
            or condition["field"] != FIRST_X_COST_SPELL_FIELD
            or condition["op"] != "eq"
            or condition["value"] is not True):
        raise SpellCastEventError("First X-cost spell condition requires an exact boolean check")
    if context.get("controller") != source.controller or context.get("has_x_cost") is not True:
        return False
    history = host.state.turn_history
    if history is None:
        return False
    events = current_turn_history_events(
        history, turn_sequence=host.state.turn_sequence, kind="spell_cast",
    )
    return sum(1 for ev in events if ev.actor == source.controller and ev.has_x_cost is True) == 1
SPELL_CAST_KEYWORD_CAPABILITY = "trigger.event.spell_cast_keyword"
CAST_SPELL_KEYWORDS = frozenset({"flying", "cascade", "infect"})
SOURCE_KICKED_CAST_CAPABILITY = "trigger.condition.source_spell_kicked"
SOURCE_KICKED_CAST_CAPABILITIES = (
    SOURCE_KICKED_CAST_CAPABILITY, "trigger.event.normalized_spell_cast", "casting.kicker.fixed_mana",
)
SOURCE_POWER_CAST_FIELD = "opposing_noncreature_cast_below_source_power"
SOURCE_POWER_CAST_CAPABILITY = "trigger.condition.cast_mana_value_below_source_power"
SOURCE_POWER_CAST_CAPABILITIES = (
    "trigger.event.normalized_spell_cast",
    SOURCE_POWER_CAST_CAPABILITY,
)
ENTRY_NUMBER_CAST_FIELD = "opponent_cast_matches_chosen_entry_number"
ENTRY_NUMBER_CAST_TEMPLATE = "opponent-cast-matches-chosen-entry-number-v1"
ENTRY_NUMBER_CAST_CAPABILITY = "trigger.condition.opponent_cast_matches_entry_number"
ENTRY_NUMBER_CAST_CAPABILITIES = (
    ENTRY_NUMBER_CAPABILITY, ENTRY_NUMBER_CAST_CAPABILITY,
    "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
    "life.change.effect", "zone.draw.library_to_hand",
)
CREATURE_GROWTH_CAST_FIELD = "controller_cast_creature_with_power_five"
CONTROLLER_CREATURE_CAST_POWER_FIELD = "controller_cast_creature_spell_power"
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
    treasure_mana_spent: int | None = None
    no_colored_mana_spent: bool | None = None
    paired_kicker_paid: PairedKickerPaid | None = None
    kicker_fingerprint: str | None = None
    caster_x_cost_spell_number: int | None = None

    def __post_init__(self) -> None:
        if (
            type(self.schema_version) is not int
            or self.schema_version not in {1, 2, 3, 4, 5, 6, 7, 8, 9, 10}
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
        self._validate_payment_facts()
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

    def _validate_payment_facts(self) -> None:
        if self.schema_version == 8 or self.schema_version in {9, 10} and self.physical_card is not None:
            if type(self.physical_card) is not bool:
                raise SpellCastEventError("Cast physical-card facts must be boolean")
        elif self.physical_card is not None:
            raise SpellCastEventError("Prior cast events cannot carry a physical-card fact")
        if self.schema_version == 10:
            if (self.kicked is not True or type(self.kicker_fingerprint) is not str
                    or re.fullmatch(r"[0-9a-f]{64}", self.kicker_fingerprint) is None):
                raise SpellCastEventError("Kicker requires its sealed printed contract")
        elif self.kicker_fingerprint is not None:
            raise SpellCastEventError("Unexpected Kicker contract")
        if self.schema_version == 9:
            if not isinstance(self.paired_kicker_paid, PairedKickerPaid) or self.kicked is not True:
                raise SpellCastEventError("Version-nine cast events require the actual paired Kicker payment")
        elif self.paired_kicker_paid is not None:
            raise SpellCastEventError("Prior cast events cannot carry paired Kicker payment")
        if self.schema_version in {7, 8, 9, 10}:
            if type(self.mana_spent_total) is not int or self.mana_spent_total<0:
                raise SpellCastEventError('Version-seven cast events require actual nonnegative paid mana')
        elif self.mana_spent_total is not None:
            raise SpellCastEventError('Legacy cast events cannot carry paid-mana facts')
        if self.treasure_mana_spent is not None and (
            self.mana_spent_total is None or type(self.treasure_mana_spent) is not int
            or not 0 < self.treasure_mana_spent <= self.mana_spent_total
        ):
            raise SpellCastEventError("Treasure payment requires its positive share of actual cast mana")
        if self.no_colored_mana_spent is not None and (
            self.schema_version not in {7, 8, 9, 10} or self.no_colored_mana_spent is not True
        ):
            raise SpellCastEventError("No-colored-mana cast fact must be True on version-seven+ events")
        if self.caster_x_cost_spell_number is not None and (
            type(self.caster_x_cost_spell_number) is not int or self.caster_x_cost_spell_number <= 0
        ):
            raise SpellCastEventError("Caster X-cost spell number must be a positive integer")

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
        if self.schema_version in {2, 3, 4, 5, 6, 7, 8, 9, 10}:
            context.update(
                {
                    "subtypes": list(self.subtypes),
                    "supertypes": list(self.supertypes),
                    "colors": list(self.colors),
                }
            )
        if self.schema_version in {3, 4, 5, 6, 7, 8, 9, 10}:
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
                        if self.schema_version in {4, 5, 6, 7, 8, 9, 10}
                        else {}
                    ),
                    **(
                        {"targets": list(self.targets or ())}
                        if self.schema_version in {5, 6, 7, 8, 9, 10}
                        else {}
                    ),
                }
            )
        if self.schema_version in {6,7, 8, 9, 10}:
            context["creature_target_controllers"] = list(self.creature_target_controllers or ())
        if self.schema_version in {7, 8, 9, 10}:
            context["mana_spent_total"] = self.mana_spent_total
        if self.schema_version == 8 or self.schema_version in {9, 10} and self.physical_card is not None:
            context["physical_card"] = self.physical_card
        if self.schema_version == 10:
            context["kicker_fingerprint"] = self.kicker_fingerprint
        if self.schema_version == 9:
            context[PAIRED_KICKER_PAID_FIELD] = self.paired_kicker_paid.to_dict()
            context[PAID_PAIRED_KICKER_PRICES] = list(self.paired_kicker_paid.selected_prices)
            if self.paired_kicker_paid.schema_version == 2:
                context[PAID_PAIRED_KICKER_LINKS] = list(self.paired_kicker_paid.selected_links)
        if self.treasure_mana_spent is not None:
            context[TREASURE_MANA_SPENT_FIELD] = self.treasure_mana_spent
        if self.no_colored_mana_spent is not None:
            context[NO_COLORED_MANA_SPENT_FIELD] = self.no_colored_mana_spent
        if self.caster_x_cost_spell_number is not None:
            context[CASTER_X_COST_SPELL_NUMBER_FIELD] = self.caster_x_cost_spell_number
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
        if version in {2, 3, 4, 5, 6, 7, 8, 9, 10}:
            expected.update({"subtypes", "supertypes", "colors"})
        if version in {3, 4, 5, 6, 7, 8, 9, 10}:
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
            if version in {4, 5, 6, 7, 8, 9, 10}:
                expected.add("phase")
            if version in {5, 6, 7, 8, 9, 10}:
                expected.add("targets")
        elif version not in {1, 2}:
            raise SpellCastEventError(
                "Unsupported normalized spell-cast event schema version"
            )
        if version in {6,7, 8, 9, 10}:
            expected.add("creature_target_controllers")
        if version in {7, 8, 9, 10}:
            expected.add("mana_spent_total")
        if version == 8 or version in {9, 10} and value.get("physical_card") is not None:
            expected.add("physical_card")
        if version == 10:
            expected.add("kicker_fingerprint")
        if version == 9:
            expected.update({PAIRED_KICKER_PAID_FIELD, PAID_PAIRED_KICKER_PRICES})
            try:
                paired = PairedKickerPaid.from_dict(value.get(PAIRED_KICKER_PAID_FIELD))
            except ValueError as exc:
                raise SpellCastEventError(str(exc)) from exc
            if paired.schema_version == 2:
                expected.add(PAID_PAIRED_KICKER_LINKS)
                links = value.get(PAID_PAIRED_KICKER_LINKS)
                if not isinstance(links, (list, tuple)) or tuple(links) != paired.selected_links:
                    raise SpellCastEventError("Derived paired Kicker links disagree with actual payment")
        if version in {7, 8, 9, 10} and value.get(TREASURE_MANA_SPENT_FIELD) is not None:
            expected.add(TREASURE_MANA_SPENT_FIELD)
        if version in {7, 8, 9, 10} and value.get(NO_COLORED_MANA_SPENT_FIELD) is not None:
            expected.add(NO_COLORED_MANA_SPENT_FIELD)
        if value.get(CASTER_X_COST_SPELL_NUMBER_FIELD) is not None:
            expected.add(CASTER_X_COST_SPELL_NUMBER_FIELD)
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
        if version == 9:
            prices = value[PAID_PAIRED_KICKER_PRICES]
            if not isinstance(prices, (list, tuple)) or tuple(prices) != paired.selected_prices:
                raise SpellCastEventError("Derived paired Kicker prices disagree with actual payment")
        else:
            paired = None
        return cls(
            schema_version=version,
            paired_kicker_paid=paired,
            kicker_fingerprint=value.get("kicker_fingerprint"),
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
                if version in {3, 4, 5, 6, 7, 8, 9, 10}
                else None
            ),
            phase=value.get("phase"),
            creature_target_controllers=tuple(arrays["creature_target_controllers"]) if version in {6,7, 8, 9, 10} else None,
            mana_spent_total=value.get('mana_spent_total'),
            physical_card=value.get("physical_card"),
            treasure_mana_spent=value.get(TREASURE_MANA_SPENT_FIELD),
            no_colored_mana_spent=value.get(NO_COLORED_MANA_SPENT_FIELD),
            caster_x_cost_spell_number=value.get(CASTER_X_COST_SPELL_NUMBER_FIELD),
            targets=(
                tuple(arrays["targets"])
                if version in {5, 6, 7, 8, 9, 10}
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


def _uses_spell_cast_mana_value_predicate(condition, operator):
    if isinstance(condition, (tuple, list)):
        return any(_uses_spell_cast_mana_value_predicate(child, operator) for child in condition)
    if not isinstance(condition, Mapping):
        return False
    return (
        condition.get("field") == "mana_value" and condition.get("op") == operator
        or any(_uses_spell_cast_mana_value_predicate(condition.get(key), operator) for key in ("all", "any", "not"))
    )


def fixed_creature_cast_mana_value_condition(values):
    if (not isinstance(values, (tuple, list)) or len(values) != 3
            or any(type(value) is not int or value < 0 for value in values)
            or tuple(sorted(set(values))) != tuple(values)):
        raise SpellCastEventError("Fixed mana-value choices require three distinct ordered nonnegative integers")
    return {"field": "mana_value", "op": "in", "value": list(values)}


def _validate_fixed_creature_cast_mana_values(condition):
    from ..replacement.immutable import thaw_value

    raw = thaw_value(condition)
    if (not isinstance(raw, dict) or set(raw) != {"all"}
            or not isinstance(raw["all"], list) or len(raw["all"]) != 3):
        raise SpellCastEventError("Fixed mana-value choices require the original controlled creature cast")
    controller, creature, choices = raw["all"]
    if (controller != {"field": "controller", "op": "eq", "value": "$source.controller"}
            or creature != {"field": "types", "op": "contains_any", "value": ["creature"]}
            or not isinstance(choices, dict)
            or choices != fixed_creature_cast_mana_value_condition(choices.get("value"))):
        raise SpellCastEventError("Fixed mana-value choices require the original controlled creature cast")


def _validate_spell_cast_mana_value_limit(condition):
    if isinstance(condition, Mapping) and set(condition) == {"all"}:
        from ..replacement.immutable import thaw_value

        clauses = thaw_value(condition["all"])
        opponent = [{"field": "controller", "op": "ne", "value": "$source.controller"}]
        own_creature = [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["creature"]},
        ]
        if not isinstance(clauses, list) or clauses[:-1] not in (opponent, own_creature):
            raise SpellCastEventError("Mana-value limit requires an opponent spell or a controlled creature spell")
        condition = clauses[-1]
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


def controlled_cast_shortfall(context, controller):
    """Read only a closed, normalized occurrence, including the announced X."""
    from _quorune_rules_native import controlled_cast_shortfall_native

    return controlled_cast_shortfall_native(SpellCastEvent.from_context(context), controller)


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
    if condition != creature_growth_cast_condition() or condition["value"] is not True:
        raise SpellCastEventError("Creature spell power requires its closed cast condition")
    power = controlled_creature_spell_power(host, context, source)
    return power is not None and power >= 5


def controlled_creature_spell_power(host, context, source):
    """Read the original spell's effective power while its cast is being dispatched."""
    from ..bestow import BESTOW_CAST_OPTION_ID
    from ..object_query import exact_numeric_characteristic

    cast = SpellCastEvent.from_context(context)
    if (source.zone != "battlefield" or source.phased_out
            or cast.controller != source.controller or "creature" not in cast.types):
        return None
    card, item = _cast_stack_entry(host, cast, rule="Creature spell power")
    if item.context.get("cost_option") == BESTOW_CAST_OPTION_ID:
        return None
    return exact_numeric_characteristic(card, host._effective_card_data(card), "power")


def _cast_stack_card(host, cast, *, rule):
    card, _ = _cast_stack_entry(host, cast, rule=rule)
    return card


def _cast_stack_entry(host, cast, *, rule):
    card = host.state.cards.get(cast.object_id)
    item = next((entry for entry in host.state.stack if entry.ref == cast.stack_ref), None)
    if (card is None or card.zone != "stack" or card.ref != cast.card_ref
            or card.logical_object_id != cast.logical_object_id
            or item is None or item.kind != "spell" or item.card_object_id != card.object_id
            or item.controller != cast.controller):
        raise SpellCastEventError(f"{rule} requires the original stack incarnation")
    return card, item


def entry_number_cast_condition():
    return {"field": ENTRY_NUMBER_CAST_FIELD, "op": "truthy", "value": True}


def entry_number_cast_effects():
    return (
        {"op": "lose_life", "player": "$context.player", "amount": 2},
        {"op": "draw", "player": "$controller", "count": 1, "private": True},
    )


def opponent_cast_matches_entry_number(host, condition, context, source):
    """Compare one committed cast against the current source's linked value."""
    from ..entry_designations import EntryDesignationKind, validate_designation
    from ..object_query import exact_numeric_characteristic

    if condition != entry_number_cast_condition() or condition["value"] is not True:
        raise SpellCastEventError("The entry number requires its closed cast comparison")
    cast = SpellCastEvent.from_context(context)
    raw = source.annotations.get("chosen_number")
    if (raw is None or source.zone != "battlefield" or source.phased_out
            or cast.controller == source.controller):
        return False
    number = int(validate_designation(EntryDesignationKind.NUMBER_ONE_TO_TEN, raw))
    card = _cast_stack_card(host, cast, rule="Entry-number cast comparison")
    if cast.mana_value == number:
        return True
    if "spacecraft" in cast.subtypes or "station" in (cast.keywords or ()):
        from .station_symbols import compiled_station_symbols

        if compiled_station_symbols(host, card) is not None:
            return False
    effective = host._effective_card_data(card)
    return any(exact_numeric_characteristic(card, effective, stat) == number
               for stat in ("power", "toughness"))


def _entry_number_cast_requirements(program, subscriptions, condition):
    from ..replacement.immutable import immutable_fingerprint

    if (subscriptions is not None or (program.event, program.active_zone) != ("spell.cast", "battlefield")
            or immutable_fingerprint(condition) != immutable_fingerprint(entry_number_cast_condition())
            or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.trigger_limit is not None
            or "intervening_condition" in program.coverage
            or immutable_fingerprint(program.effects) != immutable_fingerprint(entry_number_cast_effects())):
        raise SpellCastEventError("The chosen-number trigger requires one exact cast comparison and two ordered results")
    return ENTRY_NUMBER_CAST_CAPABILITIES


def source_kicked_cast_condition_matches(condition) -> bool:
    from ..replacement.immutable import immutable_fingerprint

    expected = {"all": [
        {"field": "controller", "op": "eq", "value": "$source.controller"},
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": "kicked", "op": "truthy", "value": True},
    ]}
    return immutable_fingerprint(condition) == immutable_fingerprint(expected)


def recheck_source_kicked_cast(host, program, context, *, controller, source_object_id) -> bool:
    from ..compiled_kicker import KickerSource, printed_kicker_spec
    from ..kicker import FixedManaKickerSpec

    try:
        original = KickerSource.from_cast(
            host, program, context, controller=controller, source_object_id=source_object_id,
        )
    except ValueError as exc:
        raise SpellCastEventError(str(exc)) from exc
    if context.get("kicked") is not True:
        return False
    spec = printed_kicker_spec(host, original.oracle_id)
    if (not source_kicked_cast_condition_matches(program.event_condition)
            or PAIRED_KICKER_PAID_FIELD in context
            or not isinstance(spec, FixedManaKickerSpec)
            or context.get("schema_version") == 10 and context.get("kicker_fingerprint") != spec.fingerprint):
        raise SpellCastEventError("The kicked trigger lost its printed fixed mana ability")
    return True


OFF_TURN_CAST_DAMAGE_CAPABILITY = "trigger.spell_cast.off_turn_caster_damage"
OFF_TURN_CAST_DAMAGE_TEMPLATE = "off-turn-cast-source-damage-v1"
OFF_TURN_CAST_DAMAGE_FIELD = "damage_off_turn_cast_controller"
OFF_TURN_CAST_DAMAGE_DEPENDENCIES = (
    OFF_TURN_CAST_DAMAGE_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "damage.amount.positive", "damage.result.player_life", "damage.source.stack_current_or_lki",
)


def off_turn_cast_condition():
    return {"field": "controller", "op": "ne", "value": "$active_player"}


def off_turn_cast_damage_effect():
    return {"op": "damage", "source": "$source", "target": "$context.controller", "amount": 4,
            OFF_TURN_CAST_DAMAGE_FIELD: 1}


def off_turn_cast_damage_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import FrozenMap

    if (OFF_TURN_CAST_DAMAGE_CAPABILITY not in program.capability_dependencies
            and not any(OFF_TURN_CAST_DAMAGE_FIELD in effect for effect in program.effects)):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(off_turn_cast_condition())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or len(program.effects) != 1
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"} <= set(program.coverage)
            or type(program.effects[0].get(OFF_TURN_CAST_DAMAGE_FIELD)) is not int
            or type(program.effects[0].get("amount")) is not int
            or FrozenMap(program.effects[0]) != FrozenMap(off_turn_cast_damage_effect())):
        raise SpellCastEventError("Off-turn caster damage requires the original intervening condition and four damage to the committed caster")
    return OFF_TURN_CAST_DAMAGE_DEPENDENCIES


def is_closed_off_turn_cast_damage_program(program):
    try:
        required = off_turn_cast_damage_program_dependencies(program)
    except (TypeError, ValueError, KeyError):
        return False
    return bool(required) and set(required) <= set(program.capability_dependencies)


def recheck_off_turn_cast_damage(state, context):
    caster = context.get("controller")
    if (context.get("event") != "spell.cast" or type(caster) is not str or caster not in state.players
            or type(context.get("stack")) is not str or not context["stack"]):
        raise SpellCastEventError("Off-turn damage lost its original committed cast controller")
    return caster != state.active_player and state.active_player in state.players


OFF_TURN_CAST_DRAW_TEMPLATE = "off-turn-cast-caster-draw-v1"
OFF_TURN_CAST_DRAW_FIELD = "draw_off_turn_cast_controller"
OFF_TURN_CAST_DRAW_DEPENDENCIES = (
    "resolution.event_player.fixed_result",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "zone.draw.library_to_hand",
)


def off_turn_cast_draw_effect():
    return {
        "op": "draw",
        "player": "$context.controller",
        "count": 1,
        "private": True,
        OFF_TURN_CAST_DRAW_FIELD: 1,
    }


def off_turn_cast_draw_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import FrozenMap

    if not any(OFF_TURN_CAST_DRAW_FIELD in effect for effect in program.effects):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(off_turn_cast_condition())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or len(program.effects) != 1
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"} <= set(program.coverage)
            or type(program.effects[0].get(OFF_TURN_CAST_DRAW_FIELD)) is not int
            or type(program.effects[0].get("count")) is not int
            or program.effects[0].get("private") is not True
            or FrozenMap(program.effects[0]) != FrozenMap(off_turn_cast_draw_effect())):
        raise SpellCastEventError("Off-turn caster draw requires the original intervening condition and one private draw")
    return OFF_TURN_CAST_DRAW_DEPENDENCIES


def bind_off_turn_cast_draw(host, item, raw):
    if OFF_TURN_CAST_DRAW_FIELD not in raw:
        return raw
    from ..replacement.immutable import FrozenMap

    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (program is None
            or item.kind not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("event") != "spell.cast"
            or item.context.get("currently_resolving") is not True
            or item.targets
            or not host.semantic_program_is_current_trusted(program)
            or not off_turn_cast_draw_program_dependencies(program)
            or FrozenMap(raw) != FrozenMap(off_turn_cast_draw_effect())):
        raise SpellCastEventError("Off-turn caster draw lost its original resolving cast trigger")
    if not recheck_off_turn_cast_damage(host.state, item.context):
        return None
    caster = item.context["controller"]
    if caster not in host.active_seats:
        return None
    return {"op": "draw", "player": caster, "count": 1, "private": True}


OFF_TURN_OPPONENT_TOKEN_CAPABILITY = "trigger.spell_cast.off_turn_opponent_fixed_token"
OFF_TURN_OPPONENT_TOKEN_TEMPLATE = "off-turn-opponent-cast-elephant-v1"
OFF_TURN_OPPONENT_TOKEN_DEPENDENCIES = (
    OFF_TURN_OPPONENT_TOKEN_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "token.creation.fixed_definition",
)


def off_turn_opponent_token_condition():
    return {"all": [
        {"field": "controller", "op": "ne", "value": "$source.controller"},
        off_turn_cast_condition(),
    ]}


def off_turn_opponent_token_effect():
    from ..compiler.token_templates import fixed_token_creation_effect_template

    return dict(fixed_token_creation_effect_template("Create a 3/3 green Elephant creature token.").effect)


def _off_turn_opponent_token_program_dependencies(program):
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..replacement.immutable import FrozenMap

    if (OFF_TURN_OPPONENT_TOKEN_CAPABILITY not in program.capability_dependencies
            and program.provenance.get("template_id") != OFF_TURN_OPPONENT_TOKEN_TEMPLATE):
        return ()
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or FrozenMap(program.event_condition or {}) != FrozenMap(off_turn_opponent_token_condition())
            or program.target_schema is not None or program.cost_schema is not None or program.handlers
            or program.trigger_limit is not None or len(program.effects) != 1
            or not {CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"} <= set(program.coverage)
            or type(program.effects[0].get("quantity")) is not int
            or FrozenMap(program.effects[0]) != FrozenMap(off_turn_opponent_token_effect())):
        raise SpellCastEventError("Off-turn opponent tokens need the exact original opposing cast and fixed result")
    return OFF_TURN_OPPONENT_TOKEN_DEPENDENCIES


SHORTFALL_FIELD = "controlled_cast_mana_shortfall"
SHORTFALL_CAPABILITY = "trigger.condition.controlled_cast_mana_shortfall"
SHORTFALL_TEMPLATE = "controlled-cast-shortfall-opponent-life-v1"
SHORTFALL_DEPENDENCIES = (
    SHORTFALL_CAPABILITY, "trigger.event.normalized_spell_cast", "trigger.placement.apnap",
    "target.revalidate_resolution", "life.change.effect",
)


def shortfall_condition():
    return {"field": SHORTFALL_FIELD, "op": "truthy", "value": True}


def shortfall_effect():
    return {"op": "lose_life", "player": "$target.0", "amount": "$context.controlled_cast_mana_shortfall"}


def shortfall_dependencies(program):
    from ..replacement.immutable import immutable_fingerprint

    if (not _uses_cast_condition_field(program.event_condition, SHORTFALL_FIELD)
            and SHORTFALL_CAPABILITY not in program.capability_dependencies
            and program.provenance.get("template_id") != SHORTFALL_TEMPLATE
            and not any(effect.get("amount") == "$context.controlled_cast_mana_shortfall"
                        for effect in program.effects)):
        return ()
    target = {"zones": ["player"], "categories": ["player"], "player_relation": "opponent", "count": 1}
    if ((program.event, program.active_zone) != ("spell.cast", "battlefield")
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or "intervening_condition" not in program.coverage
            or immutable_fingerprint(program.event_condition) != immutable_fingerprint(shortfall_condition())
            or immutable_fingerprint(program.target_schema) != immutable_fingerprint(target)
            or immutable_fingerprint(program.effects) != immutable_fingerprint((shortfall_effect(),))):
        raise SpellCastEventError("Cast shortfall requires exactly one targeted opponent life loss")
    return SHORTFALL_DEPENDENCIES


def shortfall_trigger_context(program, event, context, controller):
    if not shortfall_dependencies(program):
        return {}
    amount = controlled_cast_shortfall(context, controller)
    if event != "spell.cast" or amount is None:
        raise SpellCastEventError("Cast shortfall requires a qualifying committed cast")
    return {SHORTFALL_FIELD: amount, "event_context": SpellCastEvent.from_context(context).to_context()}


SHORTFALL_LAST_VALUE = "shortfall_last_stack_mana_value"


def pin_departing_shortfall(host, spell):
    from .stack_counter_followup import captured_stack_target_mana_value
    from ..trigger_batches import PendingTriggerBatch
    from ..trigger_processing import replace_pending_trigger_batch

    card = host.state.cards.get(spell.card_object_id)
    if card is None or card.zone != "stack":
        return

    def observes(context):
        return (SHORTFALL_FIELD in context and context.get("stack") == spell.ref
                and context["event_context"]["logical_object_id"] == card.logical_object_id)

    pending = [item.context for item in host.state.stack if observes(item.context)]
    batches = getattr(host.state, "pending_trigger_batches", ())
    indices = [index for index, batch in enumerate(batches)
               if any(observes(item.payload.get("context", {}))
                      for group in batch.groups for item in group.items)]
    if not pending and not indices:
        return
    value = captured_stack_target_mana_value(host, spell.ref)
    for context in pending:
        context[SHORTFALL_LAST_VALUE] = value
    for index in indices:
        data = batches[index].to_dict()
        for group in data["groups"]:
            for item in group["items"]:
                if observes(item.get("context", {})):
                    item["context"][SHORTFALL_LAST_VALUE] = value
        replace_pending_trigger_batch(host, index, PendingTriggerBatch.from_dict(data))


def bind_current_shortfall(host, context, controller):
    from .stack_counter_followup import captured_stack_target_mana_value

    if not recheck_shortfall(context, controller):
        return False
    cast = SpellCastEvent.from_context(context["event_context"])
    current = next((item for item in host.state.stack if item.ref == cast.stack_ref), None)
    if current is not None:
        card = host.state.cards.get(current.card_object_id)
        if current.kind != "spell" or card is None or card.logical_object_id != cast.logical_object_id:
            return False
        value = captured_stack_target_mana_value(host, cast.stack_ref)
    else:
        value = context.get(SHORTFALL_LAST_VALUE)
        if type(value) is not int or value < 0:
            return False
    amount = controlled_cast_shortfall(dict(context["event_context"], mana_value=value), controller)
    if amount is None:
        return False
    context[SHORTFALL_FIELD] = amount
    return True


def recheck_shortfall(context, controller):
    if context.get("event") != "spell.cast":
        return False
    occurrence = context.get("event_context")
    amount = controlled_cast_shortfall(occurrence, controller)
    return (amount is not None and type(context.get(SHORTFALL_FIELD)) is int
            and amount == context[SHORTFALL_FIELD] and occurrence["stack"] == context.get("stack"))


def spell_cast_event_runtime_dependencies(program, subscriptions) -> tuple[str, ...]:
    if dependencies := shortfall_dependencies(program):
        if subscriptions is not None:
            raise SpellCastEventError("Cast shortfall requires one original cast subscription")
        return dependencies
    if off_turn_token := _off_turn_opponent_token_program_dependencies(program):
        if subscriptions is not None:
            raise SpellCastEventError("Off-turn opponent tokens need exactly one original cast subscription")
        return off_turn_token
    if off_turn := off_turn_cast_damage_program_dependencies(program):
        if subscriptions is not None:
            raise SpellCastEventError("Off-turn caster damage needs one original cast subscription")
        return off_turn
    if off_turn_draw := off_turn_cast_draw_program_dependencies(program):
        if subscriptions is not None:
            raise SpellCastEventError("Off-turn caster draw needs one original cast subscription")
        return off_turn_draw
    from .affected_player_discard_capability_shapes import casting_player_discard_program_dependencies

    if casting_player_discard := casting_player_discard_program_dependencies(program):
        if subscriptions is not None:
            raise SpellCastEventError("Casting-player discard needs its one ordinary cast subscription")
        return casting_player_discard
    from .amass_capability_shapes import cast_amass_runtime_dependencies
    from .treasure_paid_cast import treasure_cast_dependencies
    from .paired_kicker_triggers import paired_kicker_trigger_program_dependencies
    from .discover_capability_shapes import (
        CAST_CREATURE_DISCOVER_CAPABILITY, CAST_CREATURE_DISCOVER_MECHANIC, cast_creature_discover_dependencies,
    )

    if treasure := treasure_cast_dependencies(program, subscriptions):
        return treasure
    if paired := paired_kicker_trigger_program_dependencies(program, subscriptions):
        return paired

    if amass := cast_amass_runtime_dependencies(program, subscriptions):
        return amass
    from .cast_spell_color_counters import runtime_dependencies as spell_color_counter_dependencies

    if colors := spell_color_counter_dependencies(program, subscriptions):
        return colors

    from .legendary_hand_reveal import legendary_hand_reveal_dependencies
    from .opponent_land_prefix import opponent_land_prefix_dependencies

    if legendary_reveal := legendary_hand_reveal_dependencies(program):
        if subscriptions is not None:
            raise SpellCastEventError("The legendary prefix needs one original normalized cast")
        return legendary_reveal

    if prefix := opponent_land_prefix_dependencies(program):
        if subscriptions is not None:
            raise SpellCastEventError("The opponent prefix needs one original controlled cast occurrence")
        return prefix
    condition = program.event_condition
    if (ENTRY_NUMBER_CAST_CAPABILITY in program.capability_dependencies
            or _uses_cast_condition_field(condition, ENTRY_NUMBER_CAST_FIELD)):
        return _entry_number_cast_requirements(program, subscriptions, condition)
    if (CAST_CREATURE_DISCOVER_CAPABILITY in program.capability_dependencies
            or CAST_CREATURE_DISCOVER_MECHANIC in program.coverage
            or _uses_cast_condition_field(condition, CONTROLLER_CREATURE_CAST_POWER_FIELD)):
        return cast_creature_discover_dependencies(program, subscriptions)
    kicked_source = program.event == "spell.cast" and source_kicked_cast_condition_matches(condition)
    if SOURCE_KICKED_CAST_CAPABILITY in program.capability_dependencies or kicked_source:
        if (not kicked_source or subscriptions is not None
                or (program.event, program.active_zone) != ("spell.cast", "stack")
                or "intervening_condition" not in program.coverage or program.cost_schema is not None
                or program.handlers or program.trigger_limit is not None):
            raise SpellCastEventError("A source's paid kicker requires its exact self-cast trigger")
        return SOURCE_KICKED_CAST_CAPABILITIES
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
    from .modified_aura_cast import modified_aura_cast_runtime_dependencies

    if modified_aura := modified_aura_cast_runtime_dependencies(program, subscriptions):
        return modified_aura
    if subscriptions is None:
        if program.event != "spell.cast":
            return ()
        cast_conditions = (program.event_condition,)
    else:
        cast_conditions = tuple(child.condition for child in subscriptions.subscriptions if child.event == "spell.cast")
    if not cast_conditions:
        return ()
    keywords = spell_cast_keyword_condition_dependencies(cast_conditions)
    choices = tuple(condition for condition in cast_conditions if _uses_spell_cast_mana_value_predicate(condition, "in"))
    if choices:
        if subscriptions is not None or program.active_zone != "battlefield":
            raise SpellCastEventError("Fixed mana-value choices require one original battlefield spell cast")
        _validate_fixed_creature_cast_mana_values(choices[0])
    limits = tuple(condition for condition in cast_conditions if _uses_spell_cast_mana_value_predicate(condition, "lte"))
    if limits:
        if program.active_zone != "battlefield":
            raise SpellCastEventError("Mana-value limits require a battlefield source")
        for condition in limits:
            _validate_spell_cast_mana_value_limit(condition)
    if subscriptions is not None or keywords or limits or choices:
        return ("trigger.event.normalized_spell_cast", *keywords)
    return ()


__all__ = ["SpellCastEvent", "SpellCastEventError", "SpellCopyEvent", "cast_creature_target_controllers"]
