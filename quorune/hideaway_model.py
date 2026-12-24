"""Closed Hideaway library selection and source-incarnation vocabulary."""

from collections.abc import Mapping
from dataclasses import dataclass

from .replacement.immutable import thaw_value


HIDEAWAY_SELECTION_VERSION = 35
HIDEAWAY_DESTINATION = "exile_face_down_hideaway"
HIDEAWAY_CAPABILITY = "trigger.keyword.hideaway"
HIDEAWAY_NUMBERED_CAPABILITY = "trigger.keyword.hideaway_numbered"
HIDEAWAY_NONLAND_CAPABILITY = "trigger.keyword.hideaway_nonland"
HIDEAWAY_MECHANIC = "hideaway"
HIDEAWAY_PAIR = "hideaway:private-library-selection"
HIDEAWAY_SOURCE_ANNOTATION = "hideaway_linked_exile_source"
HIDEAWAY_LOOK_COUNT = 4
HIDEAWAY_PLAY_OPERATION = "hideaway_linked_play"
HIDEAWAY_PLAY_MECHANIC = "linked-hideaway-power-play"
HIDEAWAY_PLAY_CAPABILITY = "zone.exile.linked_hideaway_play"
HIDEAWAY_PLAY_TEMPLATE = "hideaway-linked-power-play-v1"
HIDEAWAY_REQUIRED_POWER = 10
LINKED_SPELL_CAPABILITY = "zone.exile.linked_graveyard_free_cast"
LINKED_SPELL_PAIR = "graveyard-instant-sorcery:linked-free-casts-v1"
LINKED_SPELL_TEMPLATE = "linked-graveyard-free-casts-v1"
LINKED_SPELL_TEXT = "cast any number of cards exiled with this creature without paying their mana costs."


def linked_spell_effect(player="$controller"):
    return {"op": HIDEAWAY_PLAY_OPERATION, "schema_version": 3, "player": player,
            "spell_pair": LINKED_SPELL_PAIR}

HIDEAWAY_ATTACK_TEMPLATE = "hideaway-linked-distinct-attack-play-v1"
HIDEAWAY_ATTACK_MECHANIC = "linked-hideaway-distinct-attack-play"
HIDEAWAY_ATTACK_CAPABILITY = "zone.exile.linked_hideaway_distinct_attack"


HIDEAWAY_DAMAGE_TEMPLATE = "hideaway-linked-opponent-damage-play-v1"
HIDEAWAY_DAMAGE_MECHANIC = "linked-hideaway-opponent-damage-play"
HIDEAWAY_DAMAGE_CAPABILITY = "zone.exile.linked_hideaway_opponent_damage"
HIDEAWAY_LEGENDARY_CREATURES_TEMPLATE = "hideaway-linked-legendary-creatures-play-v1"
HIDEAWAY_REQUIRED_LEGENDARY_CREATURES = 4
HIDEAWAY_GRAVEYARD_TEMPLATE = "hideaway-upkeep-mill-graveyard-play-v1"
HIDEAWAY_GRAVEYARD_MECHANIC = "linked-hideaway-graveyard-play"
HIDEAWAY_GRAVEYARD_CAPABILITY = "zone.exile.linked_hideaway_graveyard"
HIDEAWAY_REQUIRED_GRAVEYARD = 20


def hideaway_graveyard_effect(player="$controller"):
    return {
        "op": HIDEAWAY_PLAY_OPERATION, "schema_version": 4,
        "player": player, "minimum_graveyard_cards": HIDEAWAY_REQUIRED_GRAVEYARD,
    }


def hideaway_legendary_creatures_effect(player="$controller"):
    return {
        "op": HIDEAWAY_PLAY_OPERATION, "schema_version": 3,
        "player": player, "minimum_legendary_creatures": HIDEAWAY_REQUIRED_LEGENDARY_CREATURES,
    }


def hideaway_damage_effect(player="$controller"):
    return {
        "op": HIDEAWAY_PLAY_OPERATION, "schema_version": 3,
        "player": player, "minimum_opponent_damage_this_turn": 7,
    }


def hideaway_attack_condition():
    from .continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact

    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST, amount=3, schema_version=4,
        fact=FixedPublicStateFact.CONTROLLER_DISTINCT_CREATURES_ATTACKED_THIS_TURN,
    )


def hideaway_attack_effect(player="$controller"):
    return {
        "op": HIDEAWAY_PLAY_OPERATION, "schema_version": 2,
        "player": player, "turn_condition": hideaway_attack_condition().to_dict(),
    }


@dataclass(frozen=True, slots=True)
class HideawaySelection:
    """Printed facts that bind the private window to one authority and template."""

    look_count: int
    nonland: bool = False

    def __post_init__(self):
        if type(self.look_count) is not int or self.look_count <= 0:
            raise ValueError("Hideaway needs a positive printed count")
        if type(self.nonland) is not bool:
            raise ValueError("Hideaway needs a printed source classification")

    @property
    def template_id(self) -> str:
        if self.nonland:
            return f"hideaway-private-nonland-{self.look_count}-v1"
        if self.look_count == HIDEAWAY_LOOK_COUNT:
            return "hideaway-private-four-v1"
        return f"hideaway-private-numbered-{self.look_count}-v1"

    @property
    def capabilities(self) -> tuple[str, ...]:
        # Do not let new sources or printed counts consume four-card land evidence.
        required = []
        if self.nonland:
            required.append(HIDEAWAY_NONLAND_CAPABILITY)
        if self.look_count != HIDEAWAY_LOOK_COUNT:
            required.append(HIDEAWAY_NUMBERED_CAPABILITY)
        if not required:
            required.append(HIDEAWAY_CAPABILITY)
        return (*required, "library.select.fixed_controller", "zone.change.destination_replacement",
                "zone.exile.linked_ability_pair")

    def effect(self, player="$controller"):
        return {
            # Omit the marker for all existing land programs.
            **({"nonland_source": True} if self.nonland else {}),
            "op": "fixed_library_selection",
            "schema_version": HIDEAWAY_SELECTION_VERSION,
            "player": player,
            "look_count": self.look_count,
            "public_reveal": False,
            "selected_reveal": False,
            "selection_policy": "fixed_any",
            "minimum": 1,
            "maximum": 1,
            "predicate_groups": [],
            "remainder_destination": "library_bottom",
            "remainder_order": "random",
            "selected_destination": HIDEAWAY_DESTINATION,
        }


def hideaway_selection_effect(player="$controller", *, look_count=HIDEAWAY_LOOK_COUNT, nonland=False):
    return HideawaySelection(look_count, nonland).effect(player)


def uses_hideaway_selection(value):
    return (isinstance(value, Mapping) and value.get("op") == "fixed_library_selection"
            and (value.get("schema_version") == HIDEAWAY_SELECTION_VERSION
                 or value.get("selected_destination") == HIDEAWAY_DESTINATION))


def validate_hideaway_selection(value, *, player) -> HideawaySelection:
    if (not uses_hideaway_selection(value) or type(player) is not str or not player
            or any(type(value.get(field)) is not int
                   for field in ("schema_version", "look_count", "minimum", "maximum"))
            or value.get("public_reveal") is not False or value.get("selected_reveal") is not False):
        raise ValueError("Hideaway requires an exact private selection")
    selection = HideawaySelection(value["look_count"], value.get("nonland_source", False))
    if thaw_value(value) != selection.effect(player):
        raise ValueError("Hideaway requires privately exiling one of the top N and randomizing the remainder")
    return selection


def validate_hideaway_arrangement(arrangement):
    """The trusted resolving trigger supplies the window size at commit."""
    offered = tuple(identity.ref for identity in arrangement.looked)
    if (any(ref not in offered for ref in arrangement.selected_refs)
            or arrangement.remainder_destination != "library_bottom" or arrangement.remainder_order != "random"
            or len(arrangement.selected_refs) != int(bool(arrangement.looked))
            or tuple(arrangement.remainder_refs) != tuple(
                identity.ref for identity in arrangement.looked if identity.ref not in arrangement.selected_refs
            )):
        raise ValueError("Hideaway must exile one looked-at card if possible and randomly bottom the rest")


def has_current_hideaway_source(permanent):
    return permanent.annotations.get(HIDEAWAY_SOURCE_ANNOTATION) == permanent.logical_object_id


def hideaway_play_effect(player="$controller"):
    return {
        "op": HIDEAWAY_PLAY_OPERATION, "schema_version": 1,
        "player": player, "minimum_power": HIDEAWAY_REQUIRED_POWER,
    }


def validate_hideaway_play_effect(value, *, player):
    if isinstance(value, Mapping) and "spell_pair" in value:
        if (type(player) is not str or not player or type(value.get("schema_version")) is not int
                or thaw_value(value) != linked_spell_effect(player)):
            raise ValueError("Linked free casts require the original spell pair")
        return
    if isinstance(value, Mapping) and "minimum_graveyard_cards" in value:
        if (type(player) is not str or not player or type(value.get("schema_version")) is not int
                or type(value["minimum_graveyard_cards"]) is not int
                or thaw_value(value) != hideaway_graveyard_effect(player)):
            raise ValueError("Hideaway play requires twenty or more cards in your graveyard")
        return
    if isinstance(value, Mapping) and "minimum_legendary_creatures" in value:
        if (type(player) is not str or not player or type(value.get("schema_version")) is not int
                or type(value["minimum_legendary_creatures"]) is not int
                or thaw_value(value) != hideaway_legendary_creatures_effect(player)):
            raise ValueError("Hideaway play requires controlling four or more legendary creatures")
        return
    if isinstance(value, Mapping) and "minimum_opponent_damage_this_turn" in value:
        if (type(player) is not str or not player or type(value.get("schema_version")) is not int
                or type(value["minimum_opponent_damage_this_turn"]) is not int
                or thaw_value(value) != hideaway_damage_effect(player)):
            raise ValueError("Hideaway requires seven damage dealt to one opponent this turn")
        return
    if isinstance(value, Mapping) and "turn_condition" in value:
        condition = value["turn_condition"]
        if (type(player) is not str or not player or type(value.get("schema_version")) is not int
                or not isinstance(condition, Mapping) or type(condition.get("amount")) is not int
                or type(condition.get("schema_version")) is not int or thaw_value(value) != hideaway_attack_effect(player)):
            raise ValueError("Hideaway play requires three distinct declared attackers this turn")
        return
    if (type(player) is not str or not player or not isinstance(value, Mapping)
            or type(value.get("schema_version")) is not int or type(value.get("minimum_power")) is not int
            or thaw_value(value) != hideaway_play_effect(player)):
        raise ValueError("Hideaway play requires its exact controller and ten current creature power")
