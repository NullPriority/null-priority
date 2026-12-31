"""Recognize closed draw-to-exile policies in Oracle text."""

from ..semantic_runtime.draw_exile_play import DEPENDENCIES, draw_exile_play_descriptor


_CLOSED_RULE = (
    "if you would draw a card, exile the top two cards of your library instead. "
    "you may play those cards this turn."
)


def draw_exile_play_replacement_template(text):
    if " ".join(text.split()).casefold() != _CLOSED_RULE:
        return None
    return "draw-exile-top-turn-play-v1", draw_exile_play_descriptor(), DEPENDENCIES


def opposing_draw_pair(nodes) -> bool:
    """Require the producer and private reader together, in their printed slots."""
    if len(nodes) != 2:
        return False
    producer, reader = nodes
    if (producer.kind, reader.kind) != ("replacement_effect", "static_ability"):
        return False
    if producer.active_zone != "battlefield" or reader.active_zone != "battlefield":
        return False
    return tuple(" ".join(node.text.casefold().replace("\u2019", "'").split()) for node in nodes) == (
        "if a player would draw a card, that player exiles the top card of one of their opponents' "
        "libraries face down instead.",
        "each player may look at cards they exiled with this enchantment, and they may play lands "
        "and cast spells from among those cards.",
    )
