"""Join independently validated player, cast, and trigger rule requirements."""

from ..rules.attachment_action_capability_shapes import equipped_trigger_dependencies
from ..rules.targeted_greatest_mana_sacrifice import runtime_dependencies as targeted_greatest_mana_sacrifice_dependencies
from ..rules.first_main_named_copy import runtime_dependencies as first_main_named_copy_dependencies
from ..rules.opponent_total_free_cast import runtime_dependencies as opponent_total_free_cast_dependencies
from ..rules.opponent_player_protection import runtime_dependencies as opponent_player_protection_dependencies
from ..rules.eminence_sphinx_cost import runtime_dependencies as eminence_sphinx_cost_dependencies
from ..rules.sphinx_attack_mill_cast import runtime_dependencies as sphinx_attack_mill_cast_dependencies
from ..rules.combat_enchantment_copy import runtime_dependencies as combat_enchantment_copy_dependencies
from ..rules.enduring_story import runtime_dependencies as enduring_story_dependencies
from ..rules.owned_subtype_turn_death import runtime_dependencies as owned_subtype_turn_death_dependencies
from ..rules.first_cast_reveal import runtime_dependencies as first_cast_reveal_dependencies
from ..rules.level_up_granted_attack import runtime_dependencies as level_up_granted_attack_dependencies
from ..rules.p2_b38 import combat_ending_dependencies
from ..rules.master_warcraft import runtime_dependencies as combat_override_dependencies
from ..rules.opponent_block_control import runtime_dependencies as opponent_block_control_dependencies
from ..rules.mythos_keep_types import runtime_dependencies as mythos_keep_types_dependencies
from ..rules.narset_loyalty_mana import runtime_dependencies as narset_loyalty_mana_dependencies
from ..rules.nonland_discard_counters import runtime_dependencies as nonland_discard_dependencies
from ..rules.narset_discard_reflexive import runtime_dependencies as narset_discard_reflexive_dependencies
from ..rules.ertai_entry_modes import runtime_dependencies as ertai_entry_modes_dependencies
from ..rules.token_attack_play import runtime_dependencies as token_attack_play_dependencies
from ..rules.ultimatum_search import runtime_dependencies as ultimatum_search_dependencies
from ..rules.florian_top_selection import runtime_dependencies as florian_top_selection_dependencies

from ..rules.bounty_target_and_death import runtime_dependencies as bounty_dependencies
from ..rules.fight_block_group_draw import runtime_dependencies as fight_block_dependencies
from ..rules.hybrid_combat_payment import runtime_dependencies as hybrid_combat_dependencies
from ..rules.sacrificed_source_inheritance import runtime_dependencies as inheritance_dependencies
from ..rules.floating_shield import runtime_dependencies as sacrificed_color_dependencies
from ..rules.quakebringer import runtime_dependencies as multizone_upkeep_dependencies
from ..rules.dragon_attack_hand_entry import runtime_dependencies as dragon_attack_hand_entry_dependencies
from ..rules.optional_hand_plot import runtime_dependencies as optional_hand_plot_dependencies
from ..rules.optional_saga_death_returns import runtime_dependencies as optional_saga_return_dependencies
from ..rules.pirate_damage_control import runtime_dependencies as pirate_damage_control_dependencies
from ..rules.player_turn_life_repeat import runtime_dependencies as player_turn_life_dependencies
from ..rules.saga_treasure_sacrifice import runtime_dependencies as saga_treasure_sacrifice_dependencies
from ..rules.shrine_reveal_entry import runtime_dependencies as shrine_reveal_entry_dependencies
from ..rules.dack_fayden_helping_hand import runtime_dependencies as dack_fayden_helping_hand_dependencies
from ..rules.aurora_awakener_vivid import runtime_dependencies as aurora_awakener_vivid_dependencies

from ..rules.tribal_sacrifice import dependencies as tribal_sacrifice_dependencies
from ..rules.sacrifice_return_monarch import dependencies as owner_return_dependencies
from ..rules.opponent_exile_greatest_mv import program_dependencies as opponent_exile_greatest_mv_dependencies
from ..rules.verse_counter_upkeep_enchantment import (
    verse_counter_sacrifice_program_dependencies,
    verse_counter_upkeep_program_dependencies,
)

_DECODERS = (
    (equipped_trigger_dependencies, "equipped_trigger"),
    (tribal_sacrifice_dependencies, "tribal_sacrifice"),
    (owner_return_dependencies, "sacrifice_return_monarch"),
    (combat_ending_dependencies, "optional_combat_ending"),
    (targeted_greatest_mana_sacrifice_dependencies, "targeted_greatest_mana"),
    (opponent_exile_greatest_mv_dependencies, "opponent_exile_greatest_mv"),
    (verse_counter_upkeep_program_dependencies, "verse_counter_upkeep"),
    (verse_counter_sacrifice_program_dependencies, "verse_counter_sacrifice"),
    (first_main_named_copy_dependencies, "first_main_named_copy"),
    (opponent_total_free_cast_dependencies, "opponent_total_free_cast"),
    (opponent_player_protection_dependencies, "opponent_player_protection"),
    (eminence_sphinx_cost_dependencies, "eminence_sphinx_cost"),
    (sphinx_attack_mill_cast_dependencies, "sphinx_attack_mill_cast"),
    (combat_enchantment_copy_dependencies, "combat_enchantment_copy"),
    (enduring_story_dependencies, "enduring_story"),
    (owned_subtype_turn_death_dependencies, "owned_subtype_turn_death"),
    (first_cast_reveal_dependencies, "first_cast_reveal"),
    (level_up_granted_attack_dependencies, "level_up_granted_attack"),
    (combat_override_dependencies, "combat_declaration_override"),
    (opponent_block_control_dependencies, "opponent_block_control"),
    (mythos_keep_types_dependencies, "mythos_keep_types"),
    (narset_loyalty_mana_dependencies, "narset_loyalty_mana"),
    (nonland_discard_dependencies, "nonland_discard_counters"),
    (narset_discard_reflexive_dependencies, "narset_discard_reflexive"),
    (ertai_entry_modes_dependencies, "ertai_entry_modes"),
    (token_attack_play_dependencies, "token_attack_play"),
    (ultimatum_search_dependencies, "ultimatum_search"),
    (florian_top_selection_dependencies, "florian_top_selection"),
    (bounty_dependencies, "bounty_target_and_death"),
    (fight_block_dependencies, "controlled_fight_or_block_group"),
    (hybrid_combat_dependencies, "hybrid_combat_payment"),
    (inheritance_dependencies, "sacrificed_source_inheritance"),
    (sacrificed_color_dependencies, "sacrificed_source_color_protection"),
    (multizone_upkeep_dependencies, "multizone_upkeep_damage"),
    (dragon_attack_hand_entry_dependencies, 'dragon_attack_hand_entry'),
    (optional_hand_plot_dependencies, 'optional_hand_plot'),
    (optional_saga_return_dependencies, 'optional_saga_death_returns'),
    (pirate_damage_control_dependencies, 'pirate_damage_control'),
    (player_turn_life_dependencies, 'player_turn_life_repeat'),
    (saga_treasure_sacrifice_dependencies, 'saga_treasure_sacrifice'),
    (shrine_reveal_entry_dependencies, 'shrine_reveal_entry'),
    (dack_fayden_helping_hand_dependencies, 'dack_fayden_helping_hand'),
    (aurora_awakener_vivid_dependencies, 'aurora_awakener_vivid'),
)


def independent_seat_runtime_requirements(program, required, blockers):
    for resolver, label in _DECODERS:
        try:
            required.update(resolver(program))
        except (TypeError, ValueError, KeyError) as exc:
            blockers.add(f"runtime_{label}:invalid:{exc}")
