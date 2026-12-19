from __future__ import annotations

"""Closed battlefield selection shape over existing fixed inspection policy."""

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass

from .mana_value_limit import ManaValueLimitSpec
from .replacement.immutable import thaw_value

LIBRARY_BATTLEFIELD_CAPABILITY='library.select.battlefield_controller'
LIBRARY_REVEALED_ENTRY_FOLLOWUP_CAPABILITY = "library.select.revealed_entry_followup"
LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION = 4
RANDOM_REVEALED_CREATURE_ENTRY_VERSION = 28
LAND_COUNT_CREATURE_ENTRY_VERSION = 30
PUBLIC_REVEALED_LAND_GRAVEYARD_VERSION = 32
PUBLIC_REVEALED_LAND_GRAVEYARD_CAPABILITY = "library.select.revealed_land_then_graveyard"
REVEALED_CREATURE_AND_LAND_ENTRY_VERSION = 37
PRIVATE_CREATURE_ENTRY_COUNTER_VERSION = 49
BUDGETED_NONLAND_ENTRY_VERSION = 51
BUDGETED_NONLAND_ENTRY_CAPABILITY = "library.select.budgeted_nonland_battlefield_entry"
LAND_COUNT_CREATURE_ENTRY_CAPABILITY = "library.select.creature_up_to_controlled_lands"
PRIVATE_TOP_LAND_ENTRY_VERSION = 7
PRIVATE_TOP_LAND_OPTIONAL_BOTTOM_VERSION = 8
PRIVATE_TOP_LAND_OR_HAND_VERSION = 9
PRIVATE_TOP_LAND_OR_GOBLIN_VERSION = 10
PRIVATE_TOP_LAND_VERSIONS = (
    PRIVATE_TOP_LAND_ENTRY_VERSION, PRIVATE_TOP_LAND_OPTIONAL_BOTTOM_VERSION,
    PRIVATE_TOP_LAND_OR_HAND_VERSION, PRIVATE_TOP_LAND_OR_GOBLIN_VERSION,
)
LIBRARY_SHUFFLE_REMAINDER = "library_shuffle"
_ENTRY_FIELDS={'schema_version','selected_destination','entry_tapped','mana_value_limit','entry_followup','total_mana_value_max'}


@dataclass(frozen=True, slots=True)
class RevealedCreatureEntryFollowup:
    counters: int | None
    shuffle_only: bool = False
    mana_value_max: int | None = None

    def __post_init__(self) -> None:
        if type(self.shuffle_only) is not bool:
            raise ValueError("A revealed entry followup needs a Boolean shuffle-only mode")
        if self.shuffle_only:
            if self.counters is not None or self.mana_value_max is not None:
                raise ValueError("A shuffle-only followup cannot add counters")
        elif type(self.counters) is not int or not 1 <= self.counters <= 10:
            raise ValueError("A revealed creature entry requires a bounded positive counter count")
        if self.mana_value_max is not None and (type(self.mana_value_max) is not int or self.mana_value_max < 0):
            raise ValueError("A counter entry threshold requires a nonnegative mana value")

    @classmethod
    def from_dict(cls, value: Mapping) -> RevealedCreatureEntryFollowup:
        if (isinstance(value, Mapping) and set(value) == {"schema_version", "kind"}
                and type(value["schema_version"]) is int and value["schema_version"] == 2
                and value["kind"] == "shuffle_only"):
            return cls(None, shuffle_only=True)
        if (isinstance(value, Mapping) and set(value) == {"schema_version", "counters", "mana_value_max"}
                and type(value["schema_version"]) is int and value["schema_version"] == 3
                and type(value["mana_value_max"]) is int):
            return cls(value["counters"], mana_value_max=value["mana_value_max"])
        if not isinstance(value, Mapping) or set(value) != {"counters"}:
            raise ValueError("A revealed creature entry followup has a closed shape")
        return cls(value["counters"])

    def to_dict(self) -> dict[str, int | str]:
        if self.mana_value_max is not None:
            return {"schema_version": 3, "counters": self.counters, "mana_value_max": self.mana_value_max}
        return {"counters": self.counters} if self.counters is not None else {"schema_version": 2, "kind": "shuffle_only"}


RETURN_ENTRY = "library.select.revealed_entry_self_return"
RETURN_QUOTE = "At the beginning of your end step, return this creature to its owner's hand."


def revealed_return_entry(fragment, *, player="$controller"):
    return {**random_revealed_creature_entry_effect(4, player=player),
            "schema_version": 3, "minimum": 0, "selection_policy": "up_to_matching",
            "remainder_order": "chosen", "entry_trigger": fragment}


def validate_entry_trigger(effect):
    from .ability_fragments import GrantedTriggeredAbilitySpec, ability_fragment_to_dict

    raw = thaw_value(effect)
    fragment = raw["entry_trigger"]
    if not isinstance(fragment, Mapping) or not isinstance(fragment.get("value"), Mapping):
        raise ValueError("Missing entry trigger")
    grant = GrantedTriggeredAbilitySpec.from_dict(fragment["value"])
    if (grant.schema_version != 1 or grant.event != "step.begin" or grant.label != RETURN_QUOTE
            or not grant.semantic_key.endswith(":" + grant.ability_id)
            or not grant.ability_id.endswith(":granted")
            or raw != revealed_return_entry(ability_fragment_to_dict(grant), player=raw["player"])):
        raise ValueError("Invalid revealed entry self-return trigger")
    return grant



def fixed_selection_without_entry_fields(effect):
    proxy = {key:deepcopy(value) for key,value in effect.items() if key not in _ENTRY_FIELDS}
    proxy.pop("entry_trigger", None)
    if effect.get("schema_version") == LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION:
        proxy["remainder_destination"] = "library_bottom"
    return proxy


def _validate_revealed_entry_followup(effect):
    from .object_predicate import ObjectQuerySpec

    followup = RevealedCreatureEntryFollowup.from_dict(effect.get("entry_followup"))
    groups = effect["predicate_groups"]
    creature = ObjectQuerySpec(zones=("library",), types_any=("creature",))
    if (followup.counters is None or followup.mana_value_max is not None
            or effect.get("look_count") != 10 or effect.get("public_reveal") is not True
            or effect.get("selected_reveal") is not False or effect.get("selection_policy") != "up_to_matching"
            or effect.get("minimum") != 1 or effect.get("maximum") != 1 or effect.get("remainder_order") != "random"
            or effect["entry_tapped"] or effect["mana_value_limit"] is not None or len(groups) != 1
            or len(groups[0]) != 1 or ObjectQuerySpec.from_dict(groups[0][0]) != creature):
        raise ValueError("The revealed entry followup requires one creature from ten public cards and a shuffle")


def private_creature_entry_counter_effect(*, player="$controller"):
    return {
        **random_revealed_creature_entry_effect(7, player=player),
        "schema_version": PRIVATE_CREATURE_ENTRY_COUNTER_VERSION,
        "public_reveal": False,
        "selection_policy": "up_to_matching",
        "minimum": 0,
        "entry_followup": RevealedCreatureEntryFollowup(3, mana_value_max=3).to_dict(),
    }


def validate_private_creature_entry_counter_effect(effect, *, player="$controller"):
    value = thaw_value(effect)
    if (not isinstance(value, Mapping) or type(player) is not str or not player
            or any(type(value.get(field)) is not int for field in ("schema_version", "look_count", "minimum", "maximum"))
            or any(value.get(field) is not False for field in ("public_reveal", "selected_reveal", "entry_tapped"))
            or value != private_creature_entry_counter_effect(player=player)):
        raise ValueError("Creature entry counters require the exact private choice and random bottom remainder")
    RevealedCreatureEntryFollowup.from_dict(value["entry_followup"])


def random_revealed_creature_entry_effect(look_count, *, player="$controller"):
    from .object_predicate import ObjectQuerySpec

    if type(look_count) is not int or look_count <= 0:
        raise ValueError("Random creature entry requires a positive fixed reveal count")
    creature = ObjectQuerySpec(zones=("library",), types_any=("creature",))
    return {
        "op": "fixed_library_selection", "schema_version": RANDOM_REVEALED_CREATURE_ENTRY_VERSION,
        "player": player, "look_count": look_count, "public_reveal": True, "selected_reveal": False,
        "selection_policy": "random_matching", "minimum": 1, "maximum": 1,
        "predicate_groups": [[creature.to_dict()]], "selected_destination": "battlefield",
        "entry_tapped": False, "mana_value_limit": None, "remainder_destination": "library_bottom",
        "remainder_order": "random",
    }


def validate_random_revealed_creature_entry(effect, *, player="$controller"):
    value = thaw_value(effect)
    if (not isinstance(value, Mapping)
            or any(type(value.get(field)) is not int for field in ("schema_version", "minimum", "maximum"))
            or value.get("public_reveal") is not True or value.get("selected_reveal") is not False
            or value.get("entry_tapped") is not False
            or value != random_revealed_creature_entry_effect(value.get("look_count"), player=player)):
        raise ValueError("Random creature entry requires a public reveal and a random bottom remainder")
    return value["look_count"]


def land_count_creature_entry_effect(*, player="$controller"):
    return {
        **random_revealed_creature_entry_effect(6, player=player),
        "schema_version": LAND_COUNT_CREATURE_ENTRY_VERSION,
        "public_reveal": False, "selected_reveal": True,
        "selection_policy": "up_to_matching", "minimum": 0,
        "mana_value_limit": "controlled_land_count",
    }


def validate_land_count_creature_entry(effect, *, player="$controller"):
    value = thaw_value(effect)
    if (not isinstance(value, Mapping)
            or any(type(value.get(key)) is not int for key in ("schema_version", "look_count", "minimum", "maximum"))
            or value.get("public_reveal") is not False or value.get("selected_reveal") is not True
            or value.get("entry_tapped") is not False or value != land_count_creature_entry_effect(player=player)):
        raise ValueError("Land-count creature entry requires the complete private look and optional public selection")


def public_revealed_land_graveyard_effect(look_count, *, player="$controller"):
    from .object_predicate import ObjectQuerySpec

    if type(look_count) is not int or not 1 <= look_count <= 10:
        raise ValueError("Public land entry requires a bounded fixed reveal count")
    land = ObjectQuerySpec(zones=("library",), types_all=("land",))
    return {
        "op": "fixed_library_selection", "schema_version": PUBLIC_REVEALED_LAND_GRAVEYARD_VERSION,
        "player": player, "look_count": look_count, "public_reveal": True, "selected_reveal": False,
        "selection_policy": "up_to_matching", "minimum": 0, "maximum": 1,
        "predicate_groups": [[land.to_dict()]], "selected_destination": "battlefield",
        "entry_tapped": True, "mana_value_limit": None, "remainder_destination": "graveyard",
        "remainder_order": "chosen",
    }


def validate_public_revealed_land_graveyard(effect, *, player="$controller"):
    value = thaw_value(effect)
    if (not isinstance(value, Mapping)
            or any(type(value.get(key)) is not int for key in ("schema_version", "look_count", "minimum", "maximum"))
            or value.get("public_reveal") is not True or value.get("selected_reveal") is not False
            or value.get("entry_tapped") is not True
            or value != public_revealed_land_graveyard_effect(value.get("look_count"), player=player)):
        raise ValueError("A revealed land selection requires one optional tapped land and the exact graveyard remainder")


def revealed_creature_and_land_entry_effect(count, *, player="$controller"):
    from .object_predicate import ObjectQuerySpec

    creature, land = (
        ObjectQuerySpec(zones=("library",), types_all=(kind,)).to_dict()
        for kind in ("creature", "land")
    )
    return {
        "op": "fixed_library_selection", "schema_version": REVEALED_CREATURE_AND_LAND_ENTRY_VERSION,
        "player": player, "look_count": count, "public_reveal": True, "selected_reveal": False,
        "selection_policy": "optional_slots" if count > 1 else "up_to_matching",
        "minimum": 0, "maximum": min(2, count),
        "predicate_groups": [[creature], [land]] if count > 1 else [[creature, land]],
        "selected_destination": "battlefield", "entry_tapped": False, "mana_value_limit": None,
        "remainder_destination": "library_bottom", "remainder_order": "random",
    }


def uses_revealed_creature_and_land_entry(effect):
    return isinstance(effect, Mapping) and (
        effect.get("op"), effect.get("schema_version")
    ) == ("fixed_library_selection", REVEALED_CREATURE_AND_LAND_ENTRY_VERSION)


def budgeted_nonland_entry_effect(look_count=7, total_mana_value_max=4, *, player="$controller"):
    from .object_predicate import ObjectQuerySpec

    if type(look_count) is not int or not 1 <= look_count <= 20:
        raise ValueError("Budgeted nonland entry requires a bounded positive look count")
    if type(total_mana_value_max) is not int or not 0 <= total_mana_value_max <= 20:
        raise ValueError("Budgeted nonland entry requires a bounded nonnegative mana-value budget")
    nonland = ObjectQuerySpec(
        zones=("library",),
        types_any=("artifact", "battle", "creature", "enchantment", "planeswalker"),
        excluded_types=("land",),
    )
    return {
        "op": "fixed_library_selection",
        "schema_version": BUDGETED_NONLAND_ENTRY_VERSION,
        "player": player,
        "look_count": look_count,
        "public_reveal": False,
        "selected_reveal": True,
        "selection_policy": "up_to_matching",
        "minimum": 0,
        "maximum": look_count,
        "predicate_groups": [[nonland.to_dict()]],
        "selected_destination": "battlefield",
        "entry_tapped": False,
        "mana_value_limit": None,
        "total_mana_value_max": total_mana_value_max,
        "remainder_destination": "library_bottom",
        "remainder_order": "random",
    }


def validate_budgeted_nonland_entry(effect, *, player="$controller"):
    value = thaw_value(effect)
    if (not isinstance(value, Mapping)
            or any(type(value.get(key)) is not int for key in
                   ("schema_version", "look_count", "minimum", "maximum", "total_mana_value_max"))
            or value.get("public_reveal") is not False or value.get("selected_reveal") is not True
            or value.get("entry_tapped") is not False
            or value != budgeted_nonland_entry_effect(
                value.get("look_count"), value.get("total_mana_value_max"), player=player)):
        raise ValueError("Budgeted nonland entry requires its exact private look, MV budget, and random bottom remainder")


def validate_library_battlefield_effect(effect):
    version = effect.get("schema_version") if isinstance(effect, Mapping) else None
    if version == BUDGETED_NONLAND_ENTRY_VERSION:
        validate_budgeted_nonland_entry(effect, player=effect.get("player"))
        return
    if version == PRIVATE_CREATURE_ENTRY_COUNTER_VERSION:
        validate_private_creature_entry_counter_effect(effect, player=effect.get("player"))
        return
    if version == PUBLIC_REVEALED_LAND_GRAVEYARD_VERSION:
        validate_public_revealed_land_graveyard(effect, player=effect.get("player"))
        return
    if uses_revealed_creature_and_land_entry(effect):
        value = thaw_value(effect)
        player, count = value.get("player"), value.get("look_count")
        if (type(player) is not str or not player or player.strip() != player
                or any(type(value.get(field)) is not int for field in
                       ("schema_version", "look_count", "minimum", "maximum"))
                or count < 1 or value.get("public_reveal") is not True
                or value.get("selected_reveal") is not False or value.get("entry_tapped") is not False
                or value != revealed_creature_and_land_entry_effect(count, player=player)):
            raise ValueError("Revealed creature and land entry requires its exact public partition")
        return
    if version == LAND_COUNT_CREATURE_ENTRY_VERSION:
        validate_land_count_creature_entry(effect, player=effect.get("player"))
        return
    if (not isinstance(effect,Mapping) or type(effect.get('schema_version')) is not int
            or version not in (3, LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION) or effect.get('selected_destination')!='battlefield'
            or type(effect.get('entry_tapped')) is not bool or 'mana_value_limit' not in effect
            or effect.get('remainder_destination') != (LIBRARY_SHUFFLE_REMAINDER if version == LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION else 'library_bottom')
            or (version == LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION) != ("entry_followup" in effect)):
        raise ValueError('Battlefield selection requires its closed entry and remainder shape')
    if "entry_trigger" in effect:
        validate_entry_trigger(effect)
    if effect['mana_value_limit'] is not None:ManaValueLimitSpec.from_dict(effect['mana_value_limit'])
    proxy=fixed_selection_without_entry_fields(effect);proxy['player']='$controller'
    from .rules.library_selection_capability_shapes import fixed_library_selection_node_capabilities
    if not fixed_library_selection_node_capabilities(effects=(proxy,),target_schema=None,
            mechanic_ids={'fixed-library-selection'}):
        raise ValueError('Battlefield selection lacks an owned fixed partition')
    # Broad enchantment selection still requires an attachment-choice owner.
    # The exact Saga selector uses the represented non-Aura Saga entry path.
    groups=effect['predicate_groups']
    if not groups or any(not _entry_query_is_owned(predicate) for group in groups for predicate in group):
        raise ValueError('Battlefield selection predicate requires an unrepresented entry quality')
    if version == LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION:
        _validate_revealed_entry_followup(effect)


def _entry_query_is_owned(value):
    from .object_predicate import ObjectQuerySpec
    query=ObjectQuerySpec.from_dict(value)
    kinds={'creature','land','planeswalker'}
    return (query == ObjectQuerySpec(zones=("library",), subtypes_any=("saga",))
            or bool(set(query.types_all)&kinds or query.types_any and set(query.types_any)<=kinds))


def library_mana_value_permits(effect, row, *, land_count=None):
    if effect.get("schema_version") == LAND_COUNT_CREATURE_ENTRY_VERSION:
        return ManaValueLimitSpec(land_count).permits(row.mana_value)
    limit=effect.get('mana_value_limit')
    return limit is None or ManaValueLimitSpec.from_dict(limit).permits(row.mana_value)


def private_top_land_entry_effect(*, player="$controller", may_put_on_bottom=False):
    from .object_predicate import ObjectQuerySpec

    return {
        "op": "fixed_library_selection",
        "schema_version": PRIVATE_TOP_LAND_OPTIONAL_BOTTOM_VERSION if may_put_on_bottom else PRIVATE_TOP_LAND_ENTRY_VERSION,
        "player": player, "look_count": 1, "public_reveal": False, "selected_reveal": False,
        "selection_policy": "up_to_matching", "minimum": 0, "maximum": 1,
        "predicate_groups": [[ObjectQuerySpec(zones=("library",), types_all=("land",)).to_dict()]],
        "selected_destination": "battlefield", "entry_tapped": True,
        "remainder_destination": "optional_bottom" if may_put_on_bottom else "keep_top",
        "remainder_order": "chosen",
    }


def private_top_land_or_hand_effect(*, player="$controller"):
    return {
        **private_top_land_entry_effect(player=player),
        "schema_version": PRIVATE_TOP_LAND_OR_HAND_VERSION, "remainder_destination": "hand",
    }


def private_top_land_or_goblin_effect(*, player="$controller"):
    return {
        **private_top_land_entry_effect(player=player),
        "schema_version": PRIVATE_TOP_LAND_OR_GOBLIN_VERSION,
        "otherwise_token": {
            "op": "create_token", "controller": player, "name": "Goblin Token", "quantity": 1,
            "characteristics": {
                "type_line": "Token Creature — Goblin", "literal_token_name_version": 1,
                "colors": ["R"], "power": "1", "toughness": "1",
            },
        },
    }


def validate_private_top_land_entry(effect, *, player="$controller"):
    from .object_predicate import ObjectQuerySpec
    from .replacement.immutable import thaw_value

    actual = thaw_value(effect)
    if not isinstance(actual, Mapping):
        raise ValueError("Private top land selection requires a typed effect")
    version = actual.get("schema_version")
    if version == PRIVATE_TOP_LAND_OR_HAND_VERSION:
        expected = private_top_land_or_hand_effect(player=player)
    elif version == PRIVATE_TOP_LAND_OR_GOBLIN_VERSION:
        expected = private_top_land_or_goblin_effect(player=player)
    else:
        expected = private_top_land_entry_effect(
            player=player, may_put_on_bottom=version == PRIVATE_TOP_LAND_OPTIONAL_BOTTOM_VERSION,
        )
    if (
        actual != expected
        or any(type(actual.get(key)) is not int for key in ("schema_version", "look_count", "minimum", "maximum"))
        or actual.get("public_reveal") is not False or actual.get("selected_reveal") is not False
        or actual.get("entry_tapped") is not True
        or version == PRIVATE_TOP_LAND_OR_GOBLIN_VERSION
        and type(actual["otherwise_token"]["quantity"]) is not int
    ):
        raise ValueError("Private top land selection requires its original look, land predicate and tapped entry")
    return ObjectQuerySpec.from_dict(actual["predicate_groups"][0][0])


def library_battlefield_payload_dependencies(value):
    if not isinstance(value, Mapping) or value.get("op") != "fixed_library_selection":
        return ()
    if value.get("schema_version") in PRIVATE_TOP_LAND_VERSIONS:
        validate_private_top_land_entry(value)
        return (LIBRARY_BATTLEFIELD_CAPABILITY, "library.select.fixed_controller", "zone.entry.tapped_state",
                *(("token.creation.fixed_definition",)
                  if value["schema_version"] == PRIVATE_TOP_LAND_OR_GOBLIN_VERSION else ()))
    if value.get("schema_version") == RANDOM_REVEALED_CREATURE_ENTRY_VERSION:
        validate_random_revealed_creature_entry(value)
        return (LIBRARY_BATTLEFIELD_CAPABILITY, "library.select.fixed_controller")
    if value.get("schema_version") == BUDGETED_NONLAND_ENTRY_VERSION:
        validate_budgeted_nonland_entry(value)
        return (LIBRARY_BATTLEFIELD_CAPABILITY, "library.select.fixed_controller", BUDGETED_NONLAND_ENTRY_CAPABILITY)
    if value.get("schema_version") == LAND_COUNT_CREATURE_ENTRY_VERSION:
        validate_land_count_creature_entry(value)
        return (LIBRARY_BATTLEFIELD_CAPABILITY, "library.select.fixed_controller", LAND_COUNT_CREATURE_ENTRY_CAPABILITY)
    if value.get("schema_version") == PRIVATE_CREATURE_ENTRY_COUNTER_VERSION:
        validate_private_creature_entry_counter_effect(value)
        return (LIBRARY_BATTLEFIELD_CAPABILITY, "library.select.fixed_controller",
                "counter.producer.effect_entry", "zone.change.destination_replacement")
    if value.get("schema_version") == PUBLIC_REVEALED_LAND_GRAVEYARD_VERSION:
        validate_public_revealed_land_graveyard(value)
        return (LIBRARY_BATTLEFIELD_CAPABILITY, "library.select.fixed_controller",
                "zone.entry.tapped_state", PUBLIC_REVEALED_LAND_GRAVEYARD_CAPABILITY)
    if uses_revealed_creature_and_land_entry(value):
        from .semantic_runtime.entry_admission import ENTRY_ADMISSION_CAPABILITY

        validate_library_battlefield_effect(value)
        return (LIBRARY_BATTLEFIELD_CAPABILITY, "library.select.fixed_controller", ENTRY_ADMISSION_CAPABILITY)
    if value.get('schema_version') not in (3, LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION):
        return ()
    validate_library_battlefield_effect(value)
    if value["schema_version"] == LIBRARY_REVEALED_ENTRY_FOLLOWUP_VERSION:
        return (LIBRARY_BATTLEFIELD_CAPABILITY, "library.select.fixed_controller", LIBRARY_REVEALED_ENTRY_FOLLOWUP_CAPABILITY,
                "counter.producer.effect_entry", "continuous.resolution.until_controller_next_turn",
                "target.protection.hexproof_permanent", "library.shuffle.fixed_controller")
    if "entry_trigger" in value:
        return (LIBRARY_BATTLEFIELD_CAPABILITY, "library.select.fixed_controller", RETURN_ENTRY)
    return (LIBRARY_BATTLEFIELD_CAPABILITY,'library.select.fixed_controller',
        *(('zone.entry.tapped_state',) if value['entry_tapped'] else ()))
