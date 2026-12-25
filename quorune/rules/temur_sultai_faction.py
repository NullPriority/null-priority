"""Native Temur/Sultai entry designations and current source branches."""

from ..native_rules import native
TemurSultaiFaction = native.TemurSultaiFaction
from ..entry_designations import ENTRY_DESIGNATION_CAPABILITY


ENTRY_CAP = "zone.entry.temur_sultai_designation"
MILL_CAP = "trigger.cast.faction_target_mill"
LAND_CAP = "land.play.own_graveyard.faction"
KIND = "temur_sultai_faction"
ANNOTATION = "chosen_temur_sultai_faction"
LAND_HANDLER = "permission.land.play-own-graveyard-temur-sultai.v1"
ENTRY_DEPS = (ENTRY_DESIGNATION_CAPABILITY, ENTRY_CAP)
MILL_DEPS = (
    *ENTRY_DEPS, MILL_CAP, "trigger.event.normalized_spell_cast", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "target.revalidate_resolution", "zone.mill.fixed",
)
LAND_DEPS = (*ENTRY_DEPS, LAND_CAP, "land.play.from_own_graveyard")

entry = TemurSultaiFaction.entry
condition = TemurSultaiFaction.condition
mill = TemurSultaiFaction.mill
target = TemurSultaiFaction.target
land = TemurSultaiFaction.land
runtime_dependencies = TemurSultaiFaction.runtime_dependencies
land_is_live = TemurSultaiFaction.land_is_live
