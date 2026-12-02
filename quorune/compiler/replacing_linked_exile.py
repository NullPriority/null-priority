"""Recognize the source-linked, replace-prior optional exile result."""

from ..rules.replacing_linked_exile import compiled


_TEXT = (
    "exile up to one other target creature until this vehicle leaves the battlefield. "
    "if a creature is put into exile this way, return each other card exiled with this vehicle to the "
    "battlefield under its owner's control."
)


def replacing_linked_exile_result(binding, body):
    if ((binding.event.value, binding.active_zone, binding.variant) == ("permanent.enter", "battlefield", "source_enters_or_attacks")
            and body == binding.body and " ".join(body.casefold().replace("’", "'").split()) == _TEXT):
        return compiled()
    return None
