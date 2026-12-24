"""Closed normalized-event vocabulary shared by trigger binding consumers."""
from enum import Enum
import json
from pathlib import Path

from ..attack_batch_model import DIRECT_PLAYER_ATTACK_EVENT
from ..crew import RESOLVED_CREW_EVENT
from ..day_night_model import DAY_TOGGLE_EVENT
from ..discard_effect_origin import DISCARD_BATCH_EVENT
from ..dungeon_progress import DUNGEON_COMPLETED_EVENT
from ..life_change import FIRST_LIFE_GAIN_EVENT, LIFE_LOSS_EVENT
from ..opponent_library_exile_model import OPPONENT_LIBRARY_EXILE_EVENT
from ..recipient_counter_occurrences import RECIPIENT_COUNTER_EVENT
from ..rules.attack_declaration_mana import EVENT as PLAYER_ATTACK_DECLARATION
from ..rules.attacking_opponent_library_exile import ATTACKED_PLAYER_OR_WALKER_EVENT
from ..rules.committed_nonland_mill import MILL_EVENT
from ..rules.creature_ability_activation import CREATURE_ABILITY_ACTIVATED, LOYALTY_ABILITY_ACTIVATED
from ..rules.event_subscriptions import GRAVEYARD_DEPARTURE_LOOKBACK_EVENT, LAND_PLAY_EVENT, OWNED_ZONE_EXILE_EVENT
from ..rules.first_own_turn_life_loss import EVENT as FIRST_OWN_TURN_LIFE_LOSS_EVENT
from ..rules.gift_occurrence import GIFT_GIVEN_EVENT
from ..rules.monarch_transition import MONARCH_BECAME_EVENT
from ..rules.nonmana_activation_copy_model import ABILITY_ACTIVATION_COPY_EVENT
from ..rules.phase_occurrence_model import PHASE_IN_EVENT
from ..saga_lifecycle import FINAL_SAGA_CHAPTER_RESOLVED_EVENT
from ..shared_type_doors import DOOR_UNLOCKED_EVENT
from ..source_sacrifice_model import UNATTACHMENT_EVENT
from ..transform_timestamp_model import TRANSFORM_EVENT
from ..triggered_mana_model import LAND_MANA_TAP_EVENT, SOURCE_MANA_TAP_EVENT
from ..unblocked_attacker_model import UNBLOCKED_PLAYER_ATTACK_EVENT
from ..zone_trigger_events import VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT

_IMPORTED_EVENTS = {
    "DAY_NIGHT_TOGGLE": DAY_TOGGLE_EVENT,
    "DUNGEON_COMPLETED": DUNGEON_COMPLETED_EVENT,
    "CONTROLLER_BECOMES_MONARCH": MONARCH_BECAME_EVENT,
    "PUBLIC_LAND_PLAY": LAND_PLAY_EVENT,
    "LAND_MANA_TAP": LAND_MANA_TAP_EVENT,
    "SOURCE_MANA_TAP": SOURCE_MANA_TAP_EVENT,
    "VEHICLE_CREWED": RESOLVED_CREW_EVENT,
    "PLAYER_ATTACKS": PLAYER_ATTACK_DECLARATION,
    "DIRECT_PLAYER_ATTACK": DIRECT_PLAYER_ATTACK_EVENT,
    "PLAYER_OR_WALKER_ATTACKED": ATTACKED_PLAYER_OR_WALKER_EVENT,
    "PLAYER_ATTACKED_UNBLOCKED": UNBLOCKED_PLAYER_ATTACK_EVENT,
    "OPPONENT_LIFE_LOSS": LIFE_LOSS_EVENT,
    "OPPONENT_FIRST_OWN_TURN_LIFE_LOSS": FIRST_OWN_TURN_LIFE_LOSS_EVENT,
    "CONTROLLER_FIRST_LIFE_GAIN": FIRST_LIFE_GAIN_EVENT,
    "COMMITTED_NONLAND_MILL": MILL_EVENT,
    "ROOM_DOOR_UNLOCKED": DOOR_UNLOCKED_EVENT,
    "FINAL_SAGA_CHAPTER_RESOLVED": FINAL_SAGA_CHAPTER_RESOLVED_EVENT,
    "PERMANENT_TRANSFORMS": TRANSFORM_EVENT,
    "OPPONENT_LIBRARY_EXILE_BATCH": OPPONENT_LIBRARY_EXILE_EVENT,
    "CREATURE_ACTIVATED": CREATURE_ABILITY_ACTIVATED,
    "LOYALTY_ACTIVATED": LOYALTY_ABILITY_ACTIVATED,
    "GIFT_GIVEN": GIFT_GIVEN_EVENT,
    "NONMANA_ACTIVATED": ABILITY_ACTIVATION_COPY_EVENT,
    "OWNED_ZONE_EXILE": OWNED_ZONE_EXILE_EVENT,
    "CARD_LEAVE_GRAVEYARD_LOOKBACK": GRAVEYARD_DEPARTURE_LOOKBACK_EVENT,
    "VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY": VISIBLE_OBJECT_PUT_INTO_HAND_OR_LIBRARY_EVENT,
    "CARD_DISCARDED_BATCH": DISCARD_BATCH_EVENT,
    "PERMANENT_PHASE_IN": PHASE_IN_EVENT,
    "ATTACHMENT_UNATTACHED": UNATTACHMENT_EVENT,
    "RECIPIENT_COUNTER_PLACED": RECIPIENT_COUNTER_EVENT,
}

_EVENT_SPEC = json.loads((Path(__file__).with_name("specs") / "cdata_3.json").read_text(encoding="utf-8"))[
    "trigger_event_vocabulary"
]

FixedCounterTriggerEvent = Enum(
    "FixedCounterTriggerEvent",
    [(name, _IMPORTED_EVENTS[name] if value is None else value) for name, value in _EVENT_SPEC.items()],
    type=str,
    module=__name__,
)
FixedCounterTriggerEvent.__doc__ = "Closed normalized event families accepted by this compiler slice."
