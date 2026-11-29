from __future__ import annotations

"""Read the public identity of an original match card for artwork presentation."""

from dataclasses import dataclass
from typing import Any

from .characteristic_read_frames import characteristic_read_frame
from .continuous_effect_model import Layer
from .continuous_effect_state import active_resolution_effects


@dataclass(frozen=True, slots=True)
class MatchArtworkSubject:
    seat: str
    oracle: str
    face: int


def visible_match_artwork_subject(session: Any, reference: str, face: int) -> MatchArtworkSubject | None:
    """Use a serialized actor read and the table's public presentation policy."""
    state = session.state
    card = next((item for item in state.cards.values() if item.ref == reference), None)
    if (card is None or card.zone not in {"battlefield", "command"} or card.face_down or card.phased_out
            or card.is_token or card.permanent_composition is not None or card.shared_type_doors is not None
            or card.annotations.get("copy_overrides") or card.annotations.get("hidden_after_owner_left")):
        return None
    initial = session.initial_checkpoint.get("state", {}).get("cards", {}).get(card.object_id)
    if (
        not initial or (initial.get("owner"), initial.get("oracle_id")) != (card.owner, card.oracle_id)
        or initial.get("zone") not in {"command", "library", "hand", "battlefield"}
        or any(effect.layer is Layer.COPY for effect in active_resolution_effects(state, card))
    ):
        return None
    projector = session.projector
    projector.state = state
    if not projector._card_visible(card, "spectator"):
        return None
    with characteristic_read_frame(session.engine):
        current = projector._effective(card).get("face", 0)
    if current is None:
        current = 0
    if type(current) is not int or current != face:
        return None
    return MatchArtworkSubject(card.owner, card.oracle_id, face)
