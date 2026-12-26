"""Exact command-zone provenance and public exile receipts for linked play."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..continuous_effect_model import ContinuousObjectIdentity


EMBLEM_FIELD = "linked_loyalty_exile_emblem_v1"
EXILE_FIELD = "linked_loyalty_emblem_exile_v1"


@dataclass(frozen=True, slots=True)
class LinkedLoyaltyExileReceipt:
    source: ContinuousObjectIdentity
    arrival: ContinuousObjectIdentity

    def __post_init__(self):
        if not isinstance(self.source, ContinuousObjectIdentity) or not isinstance(self.arrival, ContinuousObjectIdentity):
            raise ValueError("An emblem exile receipt requires an original source and public arrival")

    def to_dict(self):
        return {"schema_version": 1, "source": self.source.to_dict(), "arrival": self.arrival.to_dict()}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "source", "arrival"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("A linked emblem exile receipt requires its exact version and identities")
        return cls(ContinuousObjectIdentity.from_dict(value["source"]), ContinuousObjectIdentity.from_dict(value["arrival"]))


@dataclass(frozen=True, slots=True)
class LinkedEmblemOrigin:
    source: ContinuousObjectIdentity
    holder: str

    def __post_init__(self):
        if (not isinstance(self.source, ContinuousObjectIdentity)
                or type(self.holder) is not str or not self.holder or self.holder != self.holder.strip()):
            raise ValueError("Linked exile emblems require the original source and holder")

    def to_dict(self):
        return {"schema_version": 1, "source": self.source.to_dict(), "controller": self.holder}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {"schema_version", "source", "controller"}
                or type(value["schema_version"]) is not int or value["schema_version"] != 1):
            raise ValueError("A linked emblem requires its exact version, source and holder")
        return cls(ContinuousObjectIdentity.from_dict(value["source"]), value["controller"])


def emblem_source_fields(source, holder):
    return LinkedEmblemOrigin(source, holder).to_dict()


def _current_emblem_sources(state, seat, command):
    from collections import Counter

    for object_id, count in Counter(command).items():
        if count != 1:
            continue
        emblem = state.cards.get(object_id)
        if (emblem is None or emblem.object_id != object_id
                or emblem.object_kind != "emblem" or emblem.zone != "command"
                or emblem.owner != seat or emblem.controller != seat):
            continue
        marker = emblem.annotations.get(EMBLEM_FIELD)
        try:
            origin = LinkedEmblemOrigin.from_dict(marker)
        except ValueError:
            continue
        if origin.holder == seat:
            yield origin.source.object_id, origin.source.logical_object_id, seat


def current_linked_emblem_play_source(state, seat, card):
    """Authorize ordinary paid play only for the enduring emblem holder."""
    player = state.players.get(seat)
    if (player is None or not player.in_game or card.zone != "exile" or card.face_down or not card.is_card_object
            or state.cards.get(card.object_id) is not card):
        return None
    raw = card.annotations.get(EXILE_FIELD)
    if raw is None:
        return None
    try:
        receipt = LinkedLoyaltyExileReceipt.from_dict(raw)
    except ValueError:
        return None
    from ..native_rules import native
    linked_emblem_play_authorized = native.linked_emblem_play_authorized

    source = receipt.source
    if linked_emblem_play_authorized(
        seat, (source.object_id, source.logical_object_id),
        (receipt.arrival.object_id, receipt.arrival.logical_object_id),
        (card.object_id, card.logical_object_id),
        list(_current_emblem_sources(state, seat, player.zones["command"])),
    ):
        return source
    return None
