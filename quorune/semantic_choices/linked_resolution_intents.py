"""Sealed identity codecs for choices that resume a bound resolving result."""

from ..rules.discarded_card_cast import DiscardedCardCastIntent, validate_discarded_card_cast_intent_identity
from ..rules.first_cast_reveal import FirstRevealCastIntent, decode_intent as decode_first_reveal
from ..rules.loot_spell_discard_life import LootSpellDiscardIntent, decode_intent as decode_loot_spell_discard
from ..rules.nonland_discard_counters import NonlandDiscardIntent, decode_intent as decode_nonland_discard
from ..rules.narset_discard_reflexive import NarsetDiscardIntent, decode_intent as decode_narset_discard
from ..rules.optional_hand_plot import OptionalHandPlotIntent, decode_intent as decode_optional_hand_plot
from ..rules.saga_treasure_sacrifice import SagaTreasureSacrificeIntent, decode_intent as decode_saga_treasure_sacrifice
from ..rules.sphinx_attack_mill_cast import SphinxMillCastIntent, validate_intent_identity as decode_sphinx_mill
from ..rules.ultimatum_search import UltimatumCastIntent, UltimatumSearchExileIntent, decode_cast, decode_search
from ..rules.ward_waterbend import WardWaterbendPaymentIntent, decode_intent as decode_ward_waterbend
from ..semantic_runtime.conditional_activations import HandCastIntent, validate_active_hand_cast_identity
from .model import SemanticChoiceError


_LINKED_INTENTS = {
    "resolving_active_opponent_hand_cast": (HandCastIntent, validate_active_hand_cast_identity),
    "discarded_card_cast": (DiscardedCardCastIntent, validate_discarded_card_cast_intent_identity),
    "sphinx_mill_cast": (SphinxMillCastIntent, decode_sphinx_mill),
    "first_reveal_cast": (FirstRevealCastIntent, decode_first_reveal),
    "loot_spell_discard": (LootSpellDiscardIntent, decode_loot_spell_discard),
    "optional_hand_plot": (OptionalHandPlotIntent, decode_optional_hand_plot),
    "saga_treasure_sacrifice": (SagaTreasureSacrificeIntent, decode_saga_treasure_sacrifice),
    "ward_waterbend_payment": (WardWaterbendPaymentIntent, decode_ward_waterbend),
    "nonland_discard_counters": (NonlandDiscardIntent, decode_nonland_discard),
    "narset_discard": (NarsetDiscardIntent, decode_narset_discard),
    "ultimatum_search_exile": (UltimatumSearchExileIntent, decode_search),
    "ultimatum_cast": (UltimatumCastIntent, decode_cast),
}
LINKED_RESOLUTION_INTENT_TYPES = tuple(intent_type for intent_type, _ in _LINKED_INTENTS.values())
LinkedResolutionIntent = (HandCastIntent | DiscardedCardCastIntent | SphinxMillCastIntent | FirstRevealCastIntent
                          | WardWaterbendPaymentIntent | NonlandDiscardIntent | NarsetDiscardIntent | UltimatumSearchExileIntent
                          | UltimatumCastIntent | LootSpellDiscardIntent | OptionalHandPlotIntent
                          | SagaTreasureSacrificeIntent)


def linked_resolution_intent_identity(intent):
    for key, (intent_type, _) in _LINKED_INTENTS.items():
        if isinstance(intent, intent_type):
            return key, intent.identity()
    return None


def linked_resolution_intent_decoder(kind):
    row = _LINKED_INTENTS.get(kind)
    if row is None:
        return None

    def decode(value):
        try:
            return row[1](value)
        except (TypeError, ValueError) as exc:
            raise SemanticChoiceError(str(exc)) from exc

    return decode
