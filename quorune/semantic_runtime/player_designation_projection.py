"""Project public player designations without admitting private outside cards."""

from collections.abc import Mapping

from ..dungeon_catalog import DUNGEON_CATALOG
from ..city_blessing_model import player_has_citys_blessing
from ..rules.activated_companion import ROLE_FIELD
from ..rules.enduring_story import has_story


def is_public_companion(state, card):
    if card.zone != "outside" or card.face_down or card.owner not in state.players:
        return False
    role = state.players[card.owner].stats.get(ROLE_FIELD)
    return (isinstance(role, Mapping) and role.get("used") is False
            and role.get("object_id") == card.object_id and role.get("ref") == card.ref
            and role.get("outside_identity") == card.logical_object_id)


def public_player_designations(player, cards, visible, project, principal):
    result = {}
    if player.dungeon_journey is not None and player.dungeon_journey.active is not None:
        # Public labels come from the pinned graph. Only a separate decision
        # can offer a move, even when the graph has a single outgoing edge.
        room = player.dungeon_journey.active.room
        definition = DUNGEON_CATALOG[room.dungeon]
        current = definition.rooms[room.index]
        result["dungeon_room_v1"] = {
            "dungeon": definition.source_name.partition(" // ")[0],
            "room": current.label,
            "exits": [definition.rooms[index].label for index in current.exits],
        }
    if player_has_citys_blessing(player):
        result["citys_blessing"] = True
    if has_story(player):
        result["enduring_story"] = True
    role = player.stats.get(ROLE_FIELD)
    companion = cards.get(role.get("object_id")) if isinstance(role, Mapping) else None
    if companion is not None and companion.owner == player.seat and companion.zone == "outside" and visible(companion, principal):
        result["companion"] = project(companion, principal)
    return result
