"""Capability names for the fixed characteristic keywords."""

from collections.abc import Mapping

from .banding_model import LEGENDARY_BANDING_CAPABILITY, LEGENDARY_BANDING_KEYWORD


FIXED_KEYWORD_CAPABILITIES: Mapping[
    str, tuple[str, ...]
] = {
    "Banding": ("combat.banding",),
    LEGENDARY_BANDING_KEYWORD: (LEGENDARY_BANDING_CAPABILITY,),
    "Deathtouch": (
        "combat.damage.assignment.deathtouch",
        "damage.result.deathtouch",
    ),
    "Defender": ("combat.attack.defender",),
    "Double Strike": ("combat.damage.participation.strike_steps",),
    "Fear": ("combat.block.fear",),
    "First Strike": ("combat.damage.participation.strike_steps",),
    "Flying": ("combat.block.flying",),
    "Haste": (
        "activation.tap_untap_cost.haste",
        "combat.attack.haste",
    ),
    "Hexproof": ("target.protection.hexproof_permanent",),
    "Horsemanship": ("combat.block.horsemanship",),
    "Plainswalk": ("combat.block.landwalk.basic_type",),
    "Islandwalk": ("combat.block.landwalk.basic_type",),
    "Swampwalk": ("combat.block.landwalk.basic_type",),
    "Mountainwalk": ("combat.block.landwalk.basic_type",),
    "Forestwalk": ("combat.block.landwalk.basic_type",),
    "Indestructible": ("permanent.indestructible.ordinary",),
    "Infect": ("damage.result.infect",),
    "Intimidate": ("combat.block.intimidate",),
    "Lifelink": ("damage.result.lifelink",),
    "Menace": ("combat.block.menace",),
    "Reach": ("combat.block.reach",),
    "Shadow": ("combat.block.shadow",),
    "Shroud": ("target.protection.shroud_permanent",),
    "Skulk": ("combat.block.skulk",),
    "Trample": ("combat.damage.assignment.trample",),
    "Vigilance": ("combat.attack.vigilance",),
    "Wither": ("damage.result.wither",),
}
