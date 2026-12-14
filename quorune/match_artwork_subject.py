from __future__ import annotations

"""Read the public identity of an original match card for artwork presentation."""

from dataclasses import dataclass
from typing import Any

from .carddb import CardDatabase, token_art_key
from .characteristic_read_frames import characteristic_read_frame
from .continuous_effect_model import Layer
from .continuous_effect_state import active_resolution_effects


@dataclass(frozen=True, slots=True)
class MatchArtworkSubject:
    seat: str
    oracle: str
    face: int
    public: bool = True
    token_key: str | None = None
    other_visible_hand: bool = False

    @property
    def allows_shared_artwork(self) -> bool:
        return self.public or self.other_visible_hand


def created_token_art_key(card, catalog=None) -> str | None:
    traits = card.annotations.get("token_characteristics") or {}
    type_line = traits.get("type_line", "")
    if not isinstance(type_line, str) or not type_line:
        return None
    power, toughness = traits.get("power"), traits.get("toughness")
    colors, keywords = traits.get("colors") or (), traits.get("keywords") or ()
    key = token_art_key(type_line, power, toughness, colors, keywords)
    # Variable tokens are born with numeric stats. Prefer the exact printed
    # shape, then a */* print with the same name, type, color and keywords.
    if (isinstance(catalog, CardDatabase) and power is not None and power == toughness
            and not catalog.default_token_image(card.printed_name, "normal", art_key=key)):
        variable = token_art_key(type_line, "*", "*", colors, keywords)
        if catalog.default_token_image(card.printed_name, "normal", art_key=variable):
            return variable
    return key


def public_token_art_keys(session: Any) -> dict[str, str]:
    """Build stable art keys from native, face-up token creation traits."""
    state = session.state
    result = {}
    for player in state.players.values():
        for object_id in player.zones["battlefield"]:
            card = state.cards[object_id]
            if (not card.is_token or not card.oracle_id.startswith("custom-token:") or card.face_down
                    or card.phased_out or card.annotations.get("hidden_after_owner_left")):
                continue
            if key := created_token_art_key(card, getattr(session, "card_db", None)):
                result[card.ref] = key
    return result


def projected_token_art_keys(snapshot: dict[str, Any], candidates: dict[str, str]) -> dict[str, str]:
    """Filter cached candidates through the recipient's authorized card rows."""
    if not candidates:
        return {}
    return {
        card["id"]: candidates[card["id"]]
        for player in snapshot.get("players", {}).values()
        for card in player.get("bf", ())
        if card.get("tok") == 1 and card.get("cid") and card.get("n") != "?"
        and not card.get("fd") and card.get("id") in candidates
    }


def visible_match_artwork_subject(
    session: Any, reference: str, face: int, viewer_seat: str | None = None,
) -> MatchArtworkSubject | None:
    """Resolve a visible original card, including the public source of a stack item."""
    state = session.state
    stack_item = next((item for item in state.stack if item.ref == reference), None)
    if stack_item is None:
        card = next((item for item in state.cards.values() if item.ref == reference), None)
    else:
        card = state.cards.get(stack_item.card_object_id or stack_item.source_object_id)
    if (card is None or card.zone not in {"hand", "battlefield", "command", "exile", "graveyard", "stack", "library"}
            or card.face_down or card.phased_out or card.permanent_composition is not None or card.shared_type_doors is not None
            or card.annotations.get("copy_overrides") or card.annotations.get("hidden_after_owner_left")):
        return None
    if card.zone == "hand" and stack_item is not None:
        return None
    if card.is_token:
        key = created_token_art_key(card, session.card_db) if card.zone == "battlefield" and face == 0 else None
        if key is None:
            return None
        return MatchArtworkSubject(card.owner, card.oracle_id, 0, token_key=key)
    initial = session.initial_checkpoint.get("state", {}).get("cards", {}).get(card.object_id)
    if (
        not initial or (initial.get("owner"), initial.get("oracle_id")) != (card.owner, card.oracle_id)
        or initial.get("zone") not in {"command", "library", "hand", "battlefield"}
        or any(effect.layer is Layer.COPY for effect in active_resolution_effects(state, card))
    ):
        return None
    projector = session.projector
    projector.state = state
    own_hand = card.zone == "hand" and viewer_seat == card.owner
    if card.zone == "library":
        # Match the public_top projection exactly. Private looks, remembered
        # cards and a formerly revealed card below the top grant no access.
        library = state.players[card.owner].zones["library"]
        resolver = projector.library_top_visibility_resolver
        if (stack_item is not None or not library or library[-1] != card.object_id
                or resolver is None or not resolver(card.owner, None)):
            return None
        public = True
    else:
        public = not own_hand and projector._card_visible(card, "spectator")
    viewer = (
        state.players.get(viewer_seat)
        if viewer_seat is not None and card.zone == "hand" and not own_hand and not public
        else None
    )
    other_visible_hand = bool(
        viewer and viewer.in_game and projector._card_visible(card, f"pilot:{viewer_seat}")
    )
    if not (own_hand or public or other_visible_hand):
        return None
    with characteristic_read_frame(session.engine):
        current = projector._effective(card).get("face", 0)
    if current is None:
        current = 0
    if type(current) is not int or current != face:
        return None
    return MatchArtworkSubject(card.owner, card.oracle_id, face, public=public, other_visible_hand=other_visible_hand)
