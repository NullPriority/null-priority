"""Canonical handlers for player protection and persistent designations."""

from ..rules.enduring_story import StoriedHandler, StoryDwarfMultiplierHandler
from ..rules.opponent_player_protection import OpponentPlayerProtectionHandler
from .city_blessing import AscendStaticHandler
from .player_speed import StartEnginesHandler
from .player_target_protection import ControllerTurnPlayerHexproofHandler, PlayerTargetProtectionHandler


def player_protection_handlers():
    return PlayerTargetProtectionHandler(), OpponentPlayerProtectionHandler(), ControllerTurnPlayerHexproofHandler()


def designation_handlers():
    from .p2_b2_06_runtime import (
        ObscuringAetherCostReductionStaticHandler,
        PanopticProjektorMultiplierStaticHandler,
    )
    from .p2_b2_25_runtime import WaytaDamageTriggerMultiplierStaticHandler
    return (
        StartEnginesHandler(),
        AscendStaticHandler(),
        StoriedHandler(),
        StoryDwarfMultiplierHandler(),
        ObscuringAetherCostReductionStaticHandler(),
        PanopticProjektorMultiplierStaticHandler(),
        WaytaDamageTriggerMultiplierStaticHandler(),
    )
