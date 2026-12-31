from __future__ import annotations

from ..dungeon_progress import VentureProgressIntent
from ..initiative_model import TakeInitiativeIntent
from ..permanent_designations import HarnessIntent
from ..rules.library_bottom_results import LibraryBottomResultIntent, commit_library_bottom_creature_result
from ..rules.token_mill_repeat import TokenMillRepeatIntent, execute_token_mill_repeat
from ..source_sacrifice_model import FixedSourceSacrificeIntent
from ..suspect_model import SuspectIntent
from ..target_land_type_model import TargetLandTypeSettingIntent
from .announced_unblockable_power import AnnouncedUnblockablePower2Intent
from .damage_and_controller_draw_x import DamageTargetAndControllerDrawXIntent
from .earthbend_intents import EarthbendIntent, FinishEarthbendIntent, ReturnEarthbentObjectsIntent
from .ghost_vacuum import ExileGraveyardCardForGhostVacuumIntent, ReturnGhostVacuumCreaturesIntent
from .goad_draw_mana import GoadDrawAddRedIntent
from .graveyard_adventure import GrantGraveyardAdventureIntent
from .graveyard_recycling import GraveyardRecyclingIntent
from .mass_sacrifice_reanimate_prior import MassSacrificeReanimatePriorIntent
from .multi_zone_artifact_copy import MultiZoneArtifactCopyIntent
from .permanent_goad_control import PermanentGoadControlIntent
from .random_hand_look import LookRandomHandCardIntent
from .roll_d4_treasure_pass_right import RollD4TreasuresPassRightIntent
from .target_become_prepared import TargetBecomePreparedIntent
from .turn_graveyard_loss import ScheduleTurnGraveyardLossIntent


UNHANDLED_PLAYER_INTENT: object = object()


def try_execute_direct_player_intent(sink, intent) -> object:
    """Execute player-group intents that delegate straight to a module handler."""
    if isinstance(intent, FixedSourceSacrificeIntent):
        from .source_sacrifice import apply_fixed_source_sacrifice
        return intent.actor, apply_fixed_source_sacrifice(sink, intent)
    if isinstance(intent, TargetLandTypeSettingIntent):
        from ..rules.target_land_type import apply_target_land_type
        return intent.actor, apply_target_land_type(sink, intent)
    if isinstance(intent, GraveyardRecyclingIntent):
        from ..rules.graveyard_recycling import execute_graveyard_recycling
        return intent.actor, execute_graveyard_recycling(sink, intent)
    if isinstance(intent, LookRandomHandCardIntent):
        from .random_hand_look import execute_look_random_hand_card
        return intent.actor, execute_look_random_hand_card(sink, intent)
    if isinstance(intent, AnnouncedUnblockablePower2Intent):
        from .announced_unblockable_power import execute_announced_unblockable_power2
        return intent.actor, execute_announced_unblockable_power2(sink, intent)
    if isinstance(intent, DamageTargetAndControllerDrawXIntent):
        from .damage_and_controller_draw_x import execute_damage_and_draw_x
        return intent.actor, execute_damage_and_draw_x(sink, intent)
    if isinstance(intent, ScheduleTurnGraveyardLossIntent):
        from .turn_graveyard_loss import execute_schedule_turn_graveyard_loss
        return intent.actor, execute_schedule_turn_graveyard_loss(sink, intent)
    if isinstance(intent, GoadDrawAddRedIntent):
        from .goad_draw_mana import execute_goad_draw_add_red
        return intent.actor, execute_goad_draw_add_red(sink, intent)
    if isinstance(intent, PermanentGoadControlIntent):
        from .permanent_goad_control import execute_permanent_goad_control
        return intent.actor, execute_permanent_goad_control(sink, intent)
    if isinstance(intent, RollD4TreasuresPassRightIntent):
        from .roll_d4_treasure_pass_right import execute_roll_d4_treasures_pass_right
        return intent.actor, execute_roll_d4_treasures_pass_right(sink, intent)
    if isinstance(intent, TargetBecomePreparedIntent):
        from .target_become_prepared import execute_target_become_prepared
        return intent.actor, execute_target_become_prepared(sink, intent)
    if isinstance(intent, MultiZoneArtifactCopyIntent):
        from .multi_zone_artifact_copy import execute_multi_zone_artifact_copy
        return intent.actor, execute_multi_zone_artifact_copy(sink, intent)
    if isinstance(intent, ExileGraveyardCardForGhostVacuumIntent):
        from .ghost_vacuum import execute_ghost_vacuum_exile
        return intent.actor, execute_ghost_vacuum_exile(sink, intent)
    if isinstance(intent, ReturnGhostVacuumCreaturesIntent):
        from .ghost_vacuum import execute_ghost_vacuum_return
        return intent.actor, execute_ghost_vacuum_return(sink, intent)
    if isinstance(intent, MassSacrificeReanimatePriorIntent):
        from .mass_sacrifice_reanimate_prior import execute_mass_sac_reanimate_prior
        return intent.actor, execute_mass_sac_reanimate_prior(sink, intent)
    if isinstance(intent, GrantGraveyardAdventureIntent):
        from .graveyard_adventure import execute_grant_graveyard_adventure
        return intent.actor, execute_grant_graveyard_adventure(sink, intent)
    if isinstance(intent, TakeInitiativeIntent):
        from ..initiative_runtime import commit_take_initiative

        return intent.player, commit_take_initiative(sink, intent)
    if isinstance(intent, VentureProgressIntent):
        from ..dungeon_runtime import commit_venture_progress

        return intent.offer.owner, commit_venture_progress(sink, intent)
    if isinstance(intent, EarthbendIntent):
        from ..earthbend import animate_earthbend_land
        return intent.actor, animate_earthbend_land(sink, intent)
    if isinstance(intent, (HarnessIntent, SuspectIntent)):
        from ..permanent_designations import apply_harness_designation, apply_suspect_designation
        apply_designation = apply_harness_designation if isinstance(intent, HarnessIntent) else apply_suspect_designation
        return intent.actor, apply_designation(sink, intent)
    if isinstance(intent, FinishEarthbendIntent):
        from ..earthbend import finish_earthbend_land
        return intent.actor, finish_earthbend_land(sink, intent)
    if isinstance(intent, ReturnEarthbentObjectsIntent):
        from ..earthbend import return_earthbent_objects
        return intent.actor, return_earthbent_objects(sink, intent)
    if isinstance(intent, TokenMillRepeatIntent):
        return intent.actor, execute_token_mill_repeat(sink, intent)
    if isinstance(intent, LibraryBottomResultIntent):
        return intent.actor, commit_library_bottom_creature_result(sink, intent)
    return UNHANDLED_PLAYER_INTENT
