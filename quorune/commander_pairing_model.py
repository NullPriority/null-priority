"""Closed Commander setup permissions shared by decks and checkpoints."""
from enum import Enum


class CommanderPairingKind(str, Enum):
    PARTNER = "partner"
    PARTNER_WITH = "partner with"
    CHOOSE_A_BACKGROUND = "choose a background"
    DOCTORS_COMPANION = "doctor's companion"
    PARTNER_CHARACTER_SELECT = "partner—character select"
    PARTNER_FATHER_AND_SON = "partner—father & son"
    PARTNER_FRIENDS_FOREVER = "partner—friends forever"
    PARTNER_SURVIVORS = "partner—survivors"


def pairing_fields(choice: CommanderPairingKind | None) -> dict[str, str]:
    """Omit an absent choice to preserve prior checkpoint and list hashes."""
    if choice is None:
        return {}
    if not isinstance(choice, CommanderPairingKind):
        raise ValueError("Expected one typed commander pairing permission")
    return {"commander_pairing": choice.value}
