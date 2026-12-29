from __future__ import annotations
from .qualified_hexproof import keyword_type_terms

from dataclasses import dataclass, field
import re
from typing import Any, Iterable, Mapping, Sequence

from .entry_control_exchange_model import ENTRY_EXCHANGE_TARGET_FIELD, EntryExchangeTarget
from .object_predicate import (
    ObjectQueryError,
    PermanentStatePredicateSpec,
)
from .relative_power_target import (
    RELATIVE_POWER_TARGET_PREDICATES,
    RelativePowerTargetError,
    bound_relative_power_condition,
)
from .rules.aura_attachment_targets import (
    AURA_ATTACHMENT_TARGET_FIELD, AuraAttachmentTargetSpec, validate_aura_attachment_target_group,
)
from .target_forms import SHARED_PERMANENT_TYPE_PAIR_FIELD, SharedPermanentTypePair, TargetCharacteristicForm
from .target_history import (
    GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD, PLAYER_HISTORY_FIELD, TargetDamageHistorySpec, TargetPlayerHistorySpec,
)
from .target_numeric import TargetNumericCharacteristicSpec
from .pawprint_modes import (
    REPEATABLE_MODE_SELECTION_FIELD, has_repeatable_mode_slots, rebase_pawprint_controller_reference,
)


CONTROLLER_ISLAND_TARGET_PREDICATE = "creature_controller_controls_island"


ISLAND_COUNT_POWER_TARGET_PREDICATE = "creature_power_at_most_controlled_islands"
ACTIVATED_TAP_COST_TARGET_PREDICATE = "creature_with_activated_tap_cost"


PUBLIC_TARGET_ZONES = {
    "battlefield",
    "stack",
    "graveyard",
    "exile",
    "command",
    "player",
}


LEGACY_SELECTORS: dict[str, dict[str, Any]] = {
    "opponent": {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent",
    },
    "blue_spell_or_permanent": {
        "zones": ["stack", "battlefield"],
        "categories": ["spell", "permanent"],
        "colors_any": ["U"],
    },
}


def _strings(value: Any) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        values = (value,)
    elif isinstance(value, (list, tuple)):
        values = tuple(value)
    else:
        raise ValueError("Target string predicates must be strings or arrays")
    if any(type(item) is not str or not item for item in values):
        raise ValueError("Target string predicates require nonempty strings")
    if len(set(values)) != len(values):
        raise ValueError("Target string predicates require unique values")
    return values


def _optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if type(value) is not bool:
        raise ValueError("Target boolean predicates must be boolean or null")
    return value


def _optional_exact_int(
    value: Any,
    *,
    field: str,
) -> int | None:
    if value is None:
        return None
    if type(value) is not int or not 0 <= value <= 5:
        raise ValueError(f"{field} must be an exact integer from 0 through 5")
    return value


def _characteristic_forms(value: Any) -> tuple[TargetCharacteristicForm, ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError("Target characteristic_forms_any must be an array")
    forms = tuple(
        TargetCharacteristicForm.from_mapping(form) for form in value
    )
    if len(forms) != len(set(forms)):
        raise ValueError("Target characteristic forms must be unique")
    return forms


def _target_count_bounds(raw: Mapping[str, Any]) -> tuple[int, int]:
    count = raw.get("count")
    minimum = raw.get("min", raw.get("minimum", count))
    maximum = raw.get("max", raw.get("maximum", count))
    if raw.get("up_to") is not None:
        minimum = 0
        maximum = raw["up_to"]
    if minimum is not None and type(minimum) is not int:
        raise ValueError("Target minimum must be an exact integer")
    if maximum is not None and type(maximum) is not int:
        raise ValueError("Target maximum must be an exact integer")
    minimum = 1 if minimum is None else minimum
    maximum = minimum if maximum is None else maximum
    if minimum < 0 or maximum < minimum:
        raise ValueError("Target count bounds are invalid")
    return minimum, maximum


def _target_zones(raw: Mapping[str, Any]) -> tuple[str, ...]:
    zones = _strings(raw.get("zones", raw.get("zone", ("battlefield",))))
    unknown_zones = sorted(set(zones) - PUBLIC_TARGET_ZONES)
    if unknown_zones:
        raise ValueError(
            "Target schemas may not enumerate hidden/nonpublic zones: "
            + ", ".join(unknown_zones)
        )
    return zones


DEFENDING_CONTROLLER_RELATION = "defending_player"
# Legacy object filters use "opponent" for both "you don't control" and
# "an opponent controls". Preserve those records and represent CR 102.4 explicitly.
OPPOSING_CONTROLLER_RELATION = "opposing_controller"


def _target_relations(raw: Mapping[str, Any]) -> tuple[str, str, str]:
    controller = str(
        raw.get("controller", raw.get("controller_relation", "any"))
    )
    owner = str(raw.get("owner", raw.get("owner_relation", "any")))
    player = str(raw.get("player_relation", "any"))
    for name, relation in (
        ("controller", controller),
        ("owner", owner),
        ("player", player),
    ):
        allowed = {"any", "you", "opponent"}
        if name == "owner":
            allowed.add("spell_owner")
        elif name == "controller":
            allowed.update((DEFENDING_CONTROLLER_RELATION, OPPOSING_CONTROLLER_RELATION, "active_player"))
        if relation not in allowed:
            raise ValueError(f"Unknown {name} relation {relation!r}")
    return controller, owner, player


def _target_resolution_condition(
    raw: Mapping[str, Any],
    *,
    predicate: str,
) -> dict[str, Any]:
    raw_condition = raw.get("resolution_condition") or {}
    if not isinstance(raw_condition, Mapping):
        raise ValueError("Target resolution_condition must be an object")
    resolution_condition = dict(raw_condition)
    from .linked_ability_exile_model import LINKED_EXILE_COPY_TARGET_PREDICATE

    if predicate == LINKED_EXILE_COPY_TARGET_PREDICATE:
        from .rules.linked_exile_copy import linked_exile_copy_target_condition

        return linked_exile_copy_target_condition(resolution_condition)
    if predicate not in RELATIVE_POWER_TARGET_PREDICATES:
        return resolution_condition
    try:
        return bound_relative_power_condition(predicate, resolution_condition).to_dict()
    except RelativePowerTargetError as exc:
        raise ValueError(str(exc)) from exc


def _target_state_predicate(
    raw: Mapping[str, Any],
) -> PermanentStatePredicateSpec | None:
    value = raw.get("state_predicate")
    if value is None:
        return None
    try:
        return PermanentStatePredicateSpec.from_dict(value)
    except ObjectQueryError as exc:
        raise ValueError(str(exc)) from exc


def _target_numeric_characteristic(
    raw: Mapping[str, Any],
) -> TargetNumericCharacteristicSpec | None:
    value = raw.get("numeric_characteristic")
    if value is None:
        return None
    return TargetNumericCharacteristicSpec.from_mapping(value)


def _target_damage_history(
    raw: Mapping[str, Any],
) -> TargetDamageHistorySpec | None:
    value = raw.get("damage_history")
    if value is None:
        return None
    return TargetDamageHistorySpec.from_mapping(value)


def _target_characteristic_fields(
    raw: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        "categories": _strings(raw.get("categories", raw.get("category"))),
        "types_any": _strings(
            raw.get("types_any", raw.get("card_types", raw.get("type")))
        ),
        "types_all": _strings(raw.get("types_all")),
        "types_none": _strings(raw.get("types_none")),
        "subtypes_any": _strings(
            raw.get("subtypes_any", raw.get("subtype"))
        ),
        "subtypes_none": _strings(raw.get("subtypes_none")),
        "supertypes_any": _strings(
            raw.get("supertypes_any", raw.get("supertype"))
        ),
        "supertypes_none": _strings(raw.get("supertypes_none")),
        "keywords_all": _strings(raw.get("keywords_all")),
        "keywords_none": _strings(raw.get("keywords_none")),
        "colors_any": tuple(
            color.upper()
            for color in _strings(raw.get("colors_any", raw.get("colors")))
        ),
        "colors_all": tuple(
            color.upper() for color in _strings(raw.get("colors_all"))
        ),
        "colors_none": tuple(
            color.upper() for color in _strings(raw.get("colors_none"))
        ),
        "colorless": _optional_bool(raw.get("colorless")),
        "color_count_min": _optional_exact_int(
            raw.get("color_count_min"),
            field="Target color_count_min",
        ),
        "color_count_equal": _optional_exact_int(
            raw.get("color_count_equal"),
            field="Target color_count_equal",
        ),
    }


def _target_mana_value_fields(raw: Mapping[str, Any]) -> dict[str, float | None]:
    return {
        "mana_value_min": (
            float(raw["mana_value_min"])
            if raw.get("mana_value_min") is not None
            else None
        ),
        "mana_value_max": (
            float(raw["mana_value_max"])
            if raw.get("mana_value_max") is not None
            else None
        ),
        "mana_value_equal": (
            float(raw["mana_value"])
            if raw.get("mana_value") is not None
            else None
        ),
    }


def _target_boolean_fields(raw: Mapping[str, Any]) -> dict[str, Any]:
    return {
        field_name: _optional_bool(raw.get(field_name))
        for field_name in (
            "attacking",
            "blocking",
            "tapped",
            "commander",
            "token",
            "face_down",
            "land",
            "creature",
            "artifact",
            "enchantment",
            "permanent",
        )
    }


_TARGET_COMBAT_STATES = frozenset({
    "attacking", "unblocked_attacking", "blocked_attacking", "blocking", "attacking_or_blocking",
    "attacking_actor", "blocking_source", "blocked_by_source", "blocking_equipped_creature", "attacking_or_tapped",
    "attacking_actor_or_planeswalker", "blocking_or_blocked_by_source", "blocking_or_tapped",
    "nonattacking", "attacking_alone", "blocking_alone", "attacking_actor_alone",
})


def _target_combat_state(raw: Mapping[str, Any]) -> str | None:
    value = raw.get("combat_state")
    if value is None:
        return None
    if type(value) is not str or value not in _TARGET_COMBAT_STATES:
        raise ValueError("Target combat_state is unsupported")
    return value


_TARGET_GROUP_FIELDS = frozenset(
    {
        "selector",
        "count",
        "min",
        "minimum",
        "max",
        "maximum",
        "up_to",
        "zones",
        "zone",
        "categories",
        "category",
        "types_any",
        "card_types",
        "type",
        "types_all",
        "types_none",
        "subtypes_any",
        "subtypes_none",
        "subtype",
        "supertypes_any",
        "supertypes_none",
        "supertype",
        "keywords_all",
        "keywords_none",
        "colors_any",
        "colors",
        "colors_all",
        "colors_none",
        "colorless",
        "color_count_min",
        "color_count_equal",
        "mana_value_min",
        "mana_value_max",
        "mana_value",
        "controller",
        "controller_relation",
        "controller_seat",
        "owner_seat",
        ENTRY_EXCHANGE_TARGET_FIELD,
        "owner",
        "owner_relation",
        "player_relation",
        "excluded_player_seat",
        "required_rules_name",
        "unique_controlled_rules_name",
        "graveyard_attachment_entry",
        "attacking",
        "blocking",
        "combat_state",
        "tapped",
        "commander",
        "token",
        "face_down",
        "land",
        "creature",
        "artifact",
        "enchantment",
        "permanent",
        "source_exclusion",
        "exclude_source_incarnation",
        "another",
        "distinct",
        "allow_reuse",
        "same_owner",
        "different_from_groups",
        "predicate",
        "resolution_condition",
        "state_predicate",
        "characteristic_forms_any",
        "numeric_characteristic",
        "damage_history",
        GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD,
        PLAYER_HISTORY_FIELD,
        AURA_ATTACHMENT_TARGET_FIELD,
        "id",
        "group",
        # Validated by the owning compiler/capability shape rather than by
        # target selection itself.
        "support_source_context",
        # A modal definition may colocate its resolution effects with its
        # target group.  Effects remain owned by mode_effects().
        "effects",
        # Plan-level containers are consumed by target_plan(); retaining them
        # here keeps the single-group compatibility representation strict but
        # composable.
        "modes",
        "min_modes",
        "max_modes",
        "mode_count",
        "groups",
        "globally_distinct",
        "same_player_groups",
        "distinct_controllers",
        "retain_controller",
        "distinct_mana_values",
        "shared_creature_type",
        "mana_value_total_max",
        "mana_value_total_scope",
    }
)


@dataclass(frozen=True, slots=True)
class TargetGroup:
    """A declarative target domain and its structural selection constraints."""

    group_id: str = "target"
    zones: tuple[str, ...] = ("battlefield",)
    categories: tuple[str, ...] = ()
    types_any: tuple[str, ...] = ()
    types_all: tuple[str, ...] = ()
    types_none: tuple[str, ...] = ()
    subtypes_any: tuple[str, ...] = ()
    subtypes_none: tuple[str, ...] = ()
    supertypes_any: tuple[str, ...] = ()
    supertypes_none: tuple[str, ...] = ()
    keywords_all: tuple[str, ...] = ()
    keywords_none: tuple[str, ...] = ()
    colors_any: tuple[str, ...] = ()
    colors_all: tuple[str, ...] = ()
    colors_none: tuple[str, ...] = ()
    colorless: bool | None = None
    color_count_min: int | None = None
    color_count_equal: int | None = None
    mana_value_min: float | None = None
    mana_value_max: float | None = None
    mana_value_equal: float | None = None
    controller_relation: str = "any"
    controller_seat: str | None = None
    entry_exchange_target: EntryExchangeTarget | None = None
    owner_relation: str = "any"
    owner_seat: str | None = None
    player_relation: str = "any"
    attacking: bool | None = None
    blocking: bool | None = None
    combat_state: str | None = None
    tapped: bool | None = None
    commander: bool | None = None
    token: bool | None = None
    face_down: bool | None = None
    land: bool | None = None
    creature: bool | None = None
    artifact: bool | None = None
    enchantment: bool | None = None
    permanent: bool | None = None
    source_exclusion: bool = False
    exclude_source_incarnation: bool = False
    another: bool = False
    min_targets: int = 1
    max_targets: int = 1
    distinct: bool = True
    allow_reuse: bool = False
    same_owner: bool = False
    distinct_controllers: bool = False
    retain_controller: bool = False
    distinct_mana_values: bool = False
    shared_creature_type: bool = False
    mana_value_total_max: int | None = None
    mana_value_total_scope: str | None = None
    different_from_groups: tuple[str, ...] = ()
    predicate: str = ""
    resolution_condition: dict[str, Any] = field(default_factory=dict)
    state_predicate: PermanentStatePredicateSpec | None = None
    characteristic_forms_any: tuple[TargetCharacteristicForm, ...] = ()
    numeric_characteristic: TargetNumericCharacteristicSpec | None = None
    damage_history: TargetDamageHistorySpec | None = None
    player_history: TargetPlayerHistorySpec | None = None
    aura_attachment: AuraAttachmentTargetSpec | None = None
    graveyard_from_battlefield_this_turn: bool = False
    excluded_player_seat: str | None = None
    unique_controlled_rules_name: bool = False
    graveyard_attachment_entry: Mapping[str, Any] | None = None

    required_rules_name: str | None = None

    def _validate_controller_target(self):
        if self.controller_relation not in (DEFENDING_CONTROLLER_RELATION, OPPOSING_CONTROLLER_RELATION, "active_player"):
            return
        shape = self.zones, self.categories, self.types_any
        creature = shape == (("battlefield",), ("permanent",), ("creature",))
        opponent = (self.controller_relation == "active_player" and self.player_relation == "opponent"
                    and shape == (("player",), ("player",), ()))
        opposing_object = self.controller_relation == OPPOSING_CONTROLLER_RELATION and (
            shape == (("battlefield",), ("permanent",), ())
            or (shape == (("stack",), ("spell",), ("instant", "sorcery")) and self.source_exclusion)
        )
        if (not (creature or opponent or opposing_object) or self.controller_seat is not None
                or (self.min_targets, self.max_targets) != (1, 1)):
            if self.controller_relation == OPPOSING_CONTROLLER_RELATION:
                raise ValueError("An opposing controller requires one battlefield permanent or one eligible spell")
            raise ValueError("A defending-player controller requires one battlefield creature")

    def _validate_public_name_filters(self) -> None:
        if self.required_rules_name is not None and (
            type(self.required_rules_name) is not str or not self.required_rules_name
            or self.required_rules_name != self.required_rules_name.strip()
            or (self.min_targets, self.max_targets) != (1, 1)
            or (self.zones, self.categories, self.types_any) not in (
                (("battlefield",), ("permanent",), ("creature",)),
                (("graveyard",), ("card",), ()),
            )
            or (self.zones == ("graveyard",) and self.owner_relation != "you")
        ):
            raise ValueError("A named target requires one battlefield creature or one owned graveyard card and an exact rules name")
        if type(self.unique_controlled_rules_name) is not bool or self.unique_controlled_rules_name and (
            (self.zones, self.categories, self.types_any, self.controller_relation,
             self.min_targets, self.max_targets) != (("battlefield",), ("permanent",), ("enchantment",), "you", 1, 1)
        ):
            raise ValueError("Unique rules-name targeting requires one controlled enchantment")

    def _validate_graveyard_arrival(self) -> None:
        if type(self.graveyard_from_battlefield_this_turn) is not bool:
            raise ValueError("A battlefield arrival predicate must be boolean")
        if not self.graveyard_from_battlefield_this_turn:
            return
        if self.zones != ("graveyard",) or self.categories != ("card",) or self.token is not False:
            raise ValueError("A battlefield arrival predicate requires a graveyard card")
        if self.owner_relation == "you":
            return
        # Retargeting fixes each announced opponent slot to zero or one.
        if not (
            self.owner_relation == "opponent" and self.owner_seat is not None
            and not self.owner_seat.startswith("$") and self.group_id == f"seat_{self.owner_seat.casefold()}"
            and self.types_any == ("creature",) and self.distinct and not self.allow_reuse
            and 0 <= self.min_targets <= self.max_targets <= 1
        ):
            raise ValueError("Opponent arrivals require one bound creature card slot per graveyard")

    def __post_init__(self) -> None:
        self._validate_public_name_filters()
        if self.graveyard_attachment_entry is not None and (
            not isinstance(self.graveyard_attachment_entry, Mapping)
            or (self.zones, self.categories, self.owner_relation, self.subtypes_any, self.min_targets)
            != (("graveyard",), ("card",), "you", ("aura", "equipment"), 0)
        ):
            raise ValueError("Attached return targets require the original owned graveyard attachment set")
        if self.excluded_player_seat is not None and (
            type(self.excluded_player_seat) is not str or not self.excluded_player_seat
            or self.excluded_player_seat.strip() != self.excluded_player_seat
            or self.excluded_player_seat.startswith("$") and self.excluded_player_seat != "$context.original_spell_caster"
            or (self.zones, self.categories, self.min_targets, self.max_targets) != (("player",), ("player",), 1, 1)
            or self.player_relation != "any"
        ):
            raise ValueError("A caster exclusion requires one unrestricted player target and its original seat")
        if self.owner_seat is not None and (
            type(self.owner_seat) is not str or not self.owner_seat or self.owner_seat.strip() != self.owner_seat
            or self.owner_seat.startswith('$') and self.owner_seat != '$context.target'
            or not (
                (self.zones, self.categories) == (("graveyard",), ("card",))
                or (
                    (self.zones, self.categories) == (("stack",), ("spell",))
                    and not self.owner_seat.startswith('$')
                )
            )
            or (
                self.owner_relation not in {"any", "opponent"}
                and not (
                    self.owner_relation == "you"
                    and (self.zones, self.categories) == (("graveyard",), ("card",))
                    and not self.owner_seat.startswith("$")
                )
            )
        ):
            raise ValueError("Exact owner seat targets require one represented public graveyard")
        if self.entry_exchange_target is not None and (
            not isinstance(self.entry_exchange_target, EntryExchangeTarget)
            or (self.zones, self.categories, self.min_targets, self.max_targets) != (("battlefield",), ("permanent",), 1, 1)
        ):
            raise ValueError("Entry exchange requires one battlefield permanent target")
        if self.aura_attachment is not None:
            validate_aura_attachment_target_group(self)
        self._validate_controller_target()
        if any(type(value)is not bool for value in (self.distinct_controllers,self.retain_controller)):
            raise ValueError('Controller target constraints must be boolean')
        if (self.distinct_controllers or self.retain_controller) and (self.zones!=('battlefield',) or self.categories!=('permanent',)):
            raise ValueError('Controller target constraints require battlefield permanents')
        if type(self.distinct_mana_values) is not bool or (
            self.distinct_mana_values
            and (
                (self.zones, self.categories, self.owner_relation, self.types_any)
                != (("graveyard",), ("card",), "you", ("creature",))
                or self.allow_reuse or not self.distinct
            )
        ):
            raise ValueError("Distinct mana value requires a typed own-graveyard creature group")
        if type(self.shared_creature_type) is not bool or (
            self.shared_creature_type
            and (
                (self.zones, self.categories, self.owner_relation, self.types_any)
                != (("graveyard",), ("card",), "you", ("creature",))
                or self.min_targets != 2
                or self.max_targets != 2
                or self.allow_reuse
                or not self.distinct
            )
        ):
            raise ValueError("Shared creature type requires two distinct own-graveyard creature cards")
        if self.mana_value_total_scope is not None and (
            self.mana_value_total_scope != "own_graveyard" or self.mana_value_total_max is None
        ):
            raise ValueError("A scoped mana-value budget requires the supported graveyard scope and a limit")
        budget_owner = "you" if self.mana_value_total_scope == "own_graveyard" else "any"
        if self.mana_value_total_max is not None and (
            type(self.mana_value_total_max) is not int or self.mana_value_total_max < 0
            or (self.zones, self.categories, self.types_any) != (("graveyard",), ("card",), ("creature",))
            or self.owner_relation != budget_owner
            or self.min_targets != 0 or self.allow_reuse or not self.distinct
        ):
            raise ValueError("A mana-value budget requires an optional group of distinct public graveyard creatures")
        if type(self.same_owner) is not bool:
            raise ValueError("Target same_owner constraint must be boolean")
        if type(self.exclude_source_incarnation) is not bool or (
            self.exclude_source_incarnation and (self.source_exclusion or self.another)
        ):
            raise ValueError("The exact source-incarnation exclusion is a distinct boolean target constraint")
        if self.combat_state is not None and (
            type(self.combat_state) is not str
            or self.combat_state not in _TARGET_COMBAT_STATES
            or self.attacking is not None
            or self.blocking is not None
        ):
            raise ValueError(
                "Target combat_state cannot mix with legacy combat flags"
            )
        if sum(
            value is not None
            for value in (self.color_count_min, self.color_count_equal)
        ) > 1:
            raise ValueError(
                "Target color-count predicates are mutually exclusive"
            )
        for field_name in ("color_count_min", "color_count_equal"):
            value = getattr(self, field_name)
            if value is not None and (
                type(value) is not int or not 0 <= value <= 5
            ):
                raise ValueError(
                    f"Target {field_name} must be an exact integer from 0 through 5"
                )
        if self.numeric_characteristic is not None and not isinstance(
            self.numeric_characteristic,
            TargetNumericCharacteristicSpec,
        ):
            raise ValueError("Target numeric characteristic must be typed")
        if self.damage_history is not None and not isinstance(
            self.damage_history,
            TargetDamageHistorySpec,
        ):
            raise ValueError("Target damage history must be typed")
        numeric_domain = (
            self.zones == ("battlefield",)
            and self.categories == ("permanent",)
        ) or (
            self.zones == ("graveyard",)
            and self.categories == ("card",)
        )
        if self.numeric_characteristic is not None and not numeric_domain:
            raise ValueError(
                "Numeric predicates require one public permanent or graveyard card"
            )
        if self.damage_history is not None and (
            self.zones != ("battlefield",)
            or self.categories != ("permanent",)
        ):
            raise ValueError(
                "Damage-history predicates require one battlefield permanent"
            )

        self._validate_graveyard_arrival()
        if self.player_history is not None and (
            not isinstance(self.player_history, TargetPlayerHistorySpec)
            or self.zones != ("player",) or self.categories != ("player",)
            or self.min_targets != 1 or self.max_targets != 1
        ):
            raise ValueError("Player history requires one typed player target")

    def matches_type_characteristics(
        self,
        *,
        types: Iterable[str],
        subtypes: Iterable[str],
        supertypes: Iterable[str],
        keywords: Iterable[str] = (),
        power: int | None = None,
        colors: Iterable[str] | None = None,
    ) -> bool:
        """Evaluate shared type filters and the typed alternatives."""

        actual_types = {str(value).casefold() for value in types}
        actual_subtypes = {str(value).casefold() for value in subtypes}
        actual_supertypes = {str(value).casefold() for value in supertypes}
        types_any = {value.casefold() for value in self.types_any}
        types_all = {value.casefold() for value in self.types_all}
        types_none = {value.casefold() for value in self.types_none}
        if self.characteristic_forms_any:
            actual_keywords = keyword_type_terms(keywords)
            actual_colors = None if colors is None else frozenset(str(color).upper() for color in colors)
            if not any(
                form.matches(
                    types=actual_types,
                    subtypes=actual_subtypes,
                    supertypes=actual_supertypes,
                    keywords=actual_keywords,
                    power=power,
                    colors=actual_colors,
                )
                for form in self.characteristic_forms_any
            ):
                return False
        return not (
            (types_any and not actual_types.intersection(types_any))
            or (types_all and not types_all.issubset(actual_types))
            or (types_none and actual_types.intersection(types_none))
            or (
                self.subtypes_any
                and not actual_subtypes.intersection(
                    value.casefold() for value in self.subtypes_any
                )
            )
            or (
                self.subtypes_none
                and actual_subtypes.intersection(
                    value.casefold() for value in self.subtypes_none
                )
            )
            or (
                self.supertypes_any
                and not actual_supertypes.intersection(
                    value.casefold() for value in self.supertypes_any
                )
            )
            or (
                self.supertypes_none
                and actual_supertypes.intersection(
                    value.casefold() for value in self.supertypes_none
                )
            )
        )

    def matches_keyword_characteristics(
        self,
        *,
        keywords: Iterable[str],
    ) -> bool:
        """Evaluate the canonical current keyword predicate."""

        actual = keyword_type_terms(keywords)
        required = {value.casefold() for value in self.keywords_all}
        excluded = {value.casefold() for value in self.keywords_none}
        return required.issubset(actual) and not actual.intersection(excluded)

    @classmethod
    def from_mapping(
        cls,
        value: Mapping[str, Any],
        *,
        default_id: str = "target",
    ) -> "TargetGroup":
        raw = dict(value)
        unknown_fields = sorted(set(raw) - _TARGET_GROUP_FIELDS)
        if unknown_fields:
            raise ValueError(
                "Target schema has unknown fields: " + ", ".join(unknown_fields)
            )
        selector = str(raw.pop("selector", "") or "")
        if selector:
            legacy = LEGACY_SELECTORS.get(selector)
            if legacy is None:
                raise ValueError(f"Unknown legacy target selector {selector!r}")
            raw = {**legacy, **raw}
        minimum, maximum = _target_count_bounds(raw)
        zones = _target_zones(raw)
        relation, owner, player_relation = _target_relations(raw)
        predicate = str(raw.get("predicate") or "")
        fields = {
            "group_id": str(raw.get("id") or raw.get("group") or default_id),
            "zones": zones,
            **_target_characteristic_fields(raw),
            **_target_mana_value_fields(raw),
            "controller_relation": relation,
            "controller_seat": (
                str(raw["controller_seat"])
                if raw.get("controller_seat") is not None
                else None
            ),
            "entry_exchange_target": (
                EntryExchangeTarget.from_dict(raw[ENTRY_EXCHANGE_TARGET_FIELD])
                if ENTRY_EXCHANGE_TARGET_FIELD in raw else None
            ),
            "owner_relation": owner,
            "owner_seat": raw.get("owner_seat"),
            "player_relation": player_relation,
            "excluded_player_seat": raw.get("excluded_player_seat"),
            "required_rules_name": raw.get("required_rules_name"),
            "unique_controlled_rules_name": raw.get("unique_controlled_rules_name", False),
            "graveyard_attachment_entry": raw.get("graveyard_attachment_entry"),
            **_target_boolean_fields(raw),
            "combat_state": _target_combat_state(raw),
            "source_exclusion": bool(raw.get("source_exclusion", False)),
            "exclude_source_incarnation": raw.get("exclude_source_incarnation", False),
            "another": bool(raw.get("another", False)),
            "min_targets": minimum,
            "max_targets": maximum,
            "distinct": bool(raw.get("distinct", True)),
            "allow_reuse": bool(raw.get("allow_reuse", False)),
            "same_owner": _optional_bool(raw.get("same_owner")) or False,
            "distinct_controllers": raw.get('distinct_controllers',False),
            "retain_controller": raw.get('retain_controller',False),
            "distinct_mana_values": raw.get("distinct_mana_values", False),
            "shared_creature_type": raw.get("shared_creature_type", False),
            "mana_value_total_max": raw.get("mana_value_total_max"),
            "mana_value_total_scope": raw.get("mana_value_total_scope"),
            "different_from_groups": _strings(raw.get("different_from_groups")),
            "predicate": predicate,
            "resolution_condition": _target_resolution_condition(
                raw,
                predicate=predicate,
            ),
            "state_predicate": _target_state_predicate(raw),
            "characteristic_forms_any": _characteristic_forms(
                raw.get("characteristic_forms_any", [])
            ),
            "numeric_characteristic": _target_numeric_characteristic(raw),
            "damage_history": _target_damage_history(raw),
            GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD: raw.get(GRAVEYARD_BATTLEFIELD_ARRIVAL_FIELD, False),
            "player_history": (TargetPlayerHistorySpec.from_mapping(raw[PLAYER_HISTORY_FIELD])
                if PLAYER_HISTORY_FIELD in raw else None),
            "aura_attachment": (AuraAttachmentTargetSpec.from_mapping(raw[AURA_ATTACHMENT_TARGET_FIELD])
                if AURA_ATTACHMENT_TARGET_FIELD in raw else None),
        }
        return cls(**fields)

    def public_dict(self, legal_refs: Sequence[str]) -> dict[str, Any]:
        return {
            "id": self.group_id,
            "zones": list(self.zones),
            "categories": list(self.categories),
            "min": self.min_targets,
            "max": self.max_targets,
            "distinct": self.distinct,
            "allow_reuse": self.allow_reuse,
            **({"same_owner": True} if self.same_owner else {}),
            **({'distinct_controllers':True} if self.distinct_controllers else {}),
            **({'retain_controller':True} if self.retain_controller else {}),
            **({"distinct_mana_values": True} if self.distinct_mana_values else {}),
            **({"shared_creature_type": True} if self.shared_creature_type else {}),
            "different_from_groups": list(self.different_from_groups),
            "legal_refs": list(legal_refs),
        }


def owned_permanent_target_schema() -> dict[str, Any]:
    """Target one battlefield permanent owned by the acting controller."""
    return {"zones": ["battlefield"], "categories": ["permanent"], "count": 1, "owner_relation": "you"}


@dataclass(frozen=True, slots=True)
class TargetPlan:
    groups: tuple[TargetGroup, ...]
    modes: tuple[str, ...] = ()
    globally_distinct: bool = False
    same_player_groups: tuple[tuple[str, str], ...] = ()
    shared_permanent_type_pair: SharedPermanentTypePair | None = None


def _shared_permanent_type_pair(schema, groups):
    if SHARED_PERMANENT_TYPE_PAIR_FIELD not in schema:
        return None
    pair = SharedPermanentTypePair.from_mapping(schema[SHARED_PERMANENT_TYPE_PAIR_FIELD])
    if ("modes" in schema or schema.get("globally_distinct") is not True
            or tuple(group.group_id for group in groups) != (pair.left, pair.right)
            or any(group.min_targets != 1 or group.max_targets != 1
                   or group.zones != ("battlefield",) or group.categories != ("permanent",)
                   for group in groups)):
        raise ValueError("A shared permanent type pair requires two distinct required battlefield groups")
    return pair


def available_modes(schema: Mapping[str, Any]) -> tuple[str, ...]:
    modes = schema.get("modes")
    if not isinstance(modes, Mapping):
        return ()
    return tuple(str(name) for name in modes)


def has_scoped_modal_targets(schema):
    definitions=schema.get('modes') if isinstance(schema,Mapping) else None
    return isinstance(definitions,Mapping) and any(isinstance(d,Mapping)
        and d.get('group_scope')=='mode' for d in definitions.values())


def _scoped_mode_group_data(definition,mode):
    """Give a mode-local child plan its own announcement IDs and constraints."""
    raw=definition.get('groups')
    if definition.get('group_scope')!='mode' or not isinstance(raw,(list,tuple)) or not raw:
        raise ValueError('Scoped modal targets require a nonempty child plan')
    parsed=tuple(TargetGroup.from_mapping(g,default_id=f'target_{i}') for i,g in enumerate(raw))
    ids={g.group_id:f'{mode}:{g.group_id}' for g in parsed}
    if len(ids)!=len(parsed):raise ValueError('Mode-local target groups must be unique')
    distinct=definition.get('globally_distinct',False)
    if type(distinct) is not bool:raise ValueError('Mode-local distinctness must be boolean')
    groups=[]
    for value,group in zip(raw,parsed,strict=True):
        if set(group.different_from_groups)-ids.keys():
            raise ValueError('A mode-local target exclusion leaves its child plan')
        different=[ids[g] for g in group.different_from_groups]
        if distinct:different.extend(ids[g.group_id] for g in parsed if g.group_id!=group.group_id)
        groups.append({**dict(value),'id':ids[group.group_id],
            **({'different_from_groups':list(dict.fromkeys(different))} if different else {})})
    pairs=definition.get('same_player_groups',())
    if not isinstance(pairs,(list,tuple)) or any(not isinstance(p,(list,tuple)) or len(p)!=2
            or any(type(g) is not str or g not in ids for g in p) for p in pairs):
        raise ValueError('Mode-local controller relations require their child groups')
    return tuple(groups),tuple((ids[p[0]],ids[p[1]]) for p in pairs),ids


def _mode_target_groups(definition, mode):
    """CR 115.10. Resolution recipients never contribute announcement slots."""
    if "group_scope" in definition:
        return _scoped_mode_group_data(definition, mode)[0]
    groups = definition.get("groups")
    if groups is not None:
        return tuple(dict(group) for group in groups)
    # Legacy single-target modes store the target selector alongside effects.
    inline = {key: value for key, value in definition.items() if key not in {"effects", "mechanics"}}
    if not inline and definition.get("effects"):
        return ()
    return (inline,)


def target_group_mappings(
    schema: Mapping[str, Any],
    modes: Sequence[str] = (),
    *,
    require_modes: bool = True,
) -> tuple[Mapping[str, Any], ...]:
    """Read group definitions for the selected modes in announcement order."""
    selected_modes = tuple(str(mode) for mode in modes)
    mode_definitions = schema.get("modes")
    raw_groups: list[Mapping[str, Any]] = []
    if isinstance(mode_definitions, Mapping):
        from .pawprint_modes import PAWPRINT_SELECTION_FIELD, REPEATABLE_MODE_SELECTION_FIELD
        from .rules.modal_selection import canonical_modes

        ordered = canonical_modes(schema, selected_modes, require_modes=require_modes)
        if (require_modes and (schema.get(PAWPRINT_SELECTION_FIELD) or schema.get(REPEATABLE_MODE_SELECTION_FIELD))
                and ordered != tuple(mode_definitions)):
            raise ValueError("Expanded mode instances must match the paid announcement")
        if ordered != selected_modes:
            raise ValueError("Selected modes must remain in printed order")
        for mode in selected_modes:
            definition = mode_definitions.get(mode)
            if not isinstance(definition, Mapping):
                raise ValueError(f"Unknown target mode {mode!r}")
            raw_groups.extend(_mode_target_groups(definition, mode))
    else:
        groups = schema.get("groups")
        if groups is None:
            groups = [schema]
        raw_groups.extend(dict(group) for group in groups)
    return tuple(raw_groups)


def target_plan(
    schema: Mapping[str, Any],
    modes: Sequence[str] = (),
    *,
    require_modes: bool = True,
) -> TargetPlan:
    selected_modes = tuple(str(mode) for mode in modes)
    parsed = tuple(
        TargetGroup.from_mapping(group, default_id=f"target_{index}")
        for index, group in enumerate(target_group_mappings(schema, selected_modes, require_modes=require_modes))
    )
    if any(g.graveyard_from_battlefield_this_turn and g.owner_relation == "opponent" for g in parsed):
        if schema.get("globally_distinct") is not True or not all(
            g.graveyard_from_battlefield_this_turn and g.owner_relation == "opponent"
            and (g.min_targets, g.max_targets) == (0, 1) for g in parsed
        ):
            raise ValueError("Opponent graveyard arrivals require distinct optional target groups")
    group_ids = [group.group_id for group in parsed]
    if len(set(group_ids)) != len(group_ids):
        raise ValueError("Target group ids must be unique")
    definitions = schema.get('modes')
    selected = definitions.get(selected_modes[0], {}) if len(selected_modes) == 1 and isinstance(definitions,Mapping) else {}
    child = selected if isinstance(selected, Mapping) and selected.get('groups') and 'group_scope' not in selected else {}
    scoped_pairs=[]
    if isinstance(definitions,Mapping):
        for mode in selected_modes:
            if 'group_scope' in definitions[mode]:scoped_pairs.extend(_scoped_mode_group_data(definitions[mode],mode)[1])
    return TargetPlan(
        groups=parsed,
        modes=selected_modes,
        globally_distinct=bool(schema.get("globally_distinct", False) or child.get('globally_distinct',False)),
        same_player_groups=tuple(
            (str(value[0]), str(value[1]))
            for value in (*schema.get("same_player_groups", []), *child.get('same_player_groups',[]),*scoped_pairs)
            if isinstance(value, (list, tuple)) and len(value) == 2
        ),
        shared_permanent_type_pair=_shared_permanent_type_pair(schema, parsed),
    )


def _rebase_mode_effect(value: Any, offset: int, count: int, group_reference: str | None = None, group_ids=None) -> Any:
    """Project one mode-local reference tree into the chosen target sequence."""
    if isinstance(value, Mapping):
        return {
            key: _rebase_mode_effect(child, offset, count, group_reference,group_ids)
            for key, child in value.items()
        }
    if isinstance(value, list):
        return [_rebase_mode_effect(child, offset, count, group_reference,group_ids) for child in value]
    if isinstance(value, tuple):
        return tuple(_rebase_mode_effect(child, offset, count, group_reference,group_ids) for child in value)
    if value == "$targets":
        if group_reference is not None:
            return group_reference
        return [f"$target.{offset + index}" for index in range(count)]
    if not isinstance(value, str):
        return value
    if group_ids and value.startswith('$target_group.'):
        identity=value.removeprefix('$target_group.')
        local,separator,attribute=identity.partition('.')
        if local in group_ids:return '$target_group.'+group_ids[local]+(separator+attribute if separator else '')
    match = re.fullmatch(
        r"\$target(?P<attribute>\.(?:controller|owner|mana_value|colors|type_line))?"
        r"(?P<separator>[.\[])(?P<index>\d+)(?P<close>\]?)",
        value,
    )
    if match is None:
        return value
    local_index = int(match.group("index"))
    if local_index >= count:
        return value
    return (
        "$target"
        f"{match.group('attribute') or ''}"
        f"{match.group('separator')}"
        f"{offset + local_index}"
        f"{match.group('close')}"
    )


def _mode_target_frames(
    schema: Mapping[str, Any], modes: Sequence[str],
    target_groups: Mapping[str, Sequence[Any]] | None,
) -> tuple[tuple[Mapping[str, Any], int, str | None], ...]:
    """Use the same normalized groups and IDs as target selection."""
    # An expanded quote fixes the full set of paid instances even when
    # a reader would otherwise accept a partial modal preview.
    plan = target_plan(schema, modes, require_modes=has_repeatable_mode_slots(schema))
    cursor = 0
    frames = []
    for mode in modes:
        definition = schema['modes'][str(mode)]
        raw = definition.get('groups')
        group_count = len(_mode_target_groups(definition, mode))
        groups = plan.groups[cursor:cursor + group_count]
        count = (
            sum(len(target_groups.get(group.group_id, ())) for group in groups)
            if target_groups is not None else sum(group.max_targets for group in groups)
        )
        reference = f'$target_group.{groups[0].group_id}' if raw is None and len(groups)==1 else None
        frames.append((definition, count, reference))
        cursor += group_count
    return tuple(frames)


def mode_effects(
    schema: Mapping[str, Any],
    modes: Sequence[str],
    *,
    target_groups: Mapping[str, Sequence[Any]] | None = None,
) -> list[dict[str, Any]]:
    if not isinstance(schema.get('modes'), Mapping):
        return []
    effects = []
    target_offset = 0
    for mode,(definition, count, group_reference) in zip(modes,_mode_target_frames(schema, modes, target_groups),strict=True):
        group_ids=_scoped_mode_group_data(definition,mode)[2] if 'group_scope' in definition else None
        for effect in definition.get('effects', ()):
            rebased=_rebase_mode_effect(dict(effect),target_offset,count,group_reference,group_ids)
            if has_repeatable_mode_slots(schema):
                rebased = rebase_pawprint_controller_reference(
                    rebased, target_offset, count, live_controller=schema.get(REPEATABLE_MODE_SELECTION_FIELD) is True,
                )
            if has_scoped_modal_targets(schema) or schema.get(REPEATABLE_MODE_SELECTION_FIELD) is True:
                from .token_copy_recipes import executable_copy_effects
                for copy in executable_copy_effects((rebased,)):
                    if copy['copy_spec'].get('origin')=='target':
                        if count!=1:raise ValueError('A modal target-copy recipe requires its one declared target')
                        copy['_copy_target']={'schema_version':1,'index':target_offset}
            effects.append(rebased)
        target_offset += count
    return effects
