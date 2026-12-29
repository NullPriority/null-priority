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
    copy_number: int | None = None

    @property
    def allows_shared_artwork(self) -> bool:
        return self.public or self.other_visible_hand


def _registered_copy(cards, initial) -> int | None:
    """Rank original registration serials, independent of shuffle, zone and JSON key order."""
    owner = initial["owner"]
    def serial(row):
        ref = row.get("ref", "")
        if isinstance(ref, str) and ref.startswith(owner) and ref[len(owner):].isdecimal():
            return int(ref[len(owner):])
        return None

    number = serial(initial)
    if number is None:
        return None
    return 1 + sum(
        1 for row in cards.values()
        if row.get("owner") == owner and row.get("oracle_id") == initial["oracle_id"]
        and (other := serial(row)) is not None and other < number
    )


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


def _registered_original(session, card):
    state = session.state
    initial = session.initial_checkpoint.get("state", {}).get("cards", {}).get(card.object_id)
    if (
        not initial or (initial.get("owner"), initial.get("oracle_id")) != (card.owner, card.oracle_id)
        or initial.get("zone") not in {"command", "library", "hand", "battlefield"}
        or any(effect.layer is Layer.COPY for effect in active_resolution_effects(state, card))
    ):
        return None
    return initial


def projected_print_faces(session, snapshot, tokens, principal):
    """Indexes of original faces visible in this exact live projection, never deck order."""
    if not principal.startswith("pilot:"):
        return ()
    rows = {}
    for seat, player in snapshot.get("players", {}).items():
        visible = [*player.get("bf", ()), *player.get("cmd", ()), *player.get("ex", ()),
                   *player.get("gy", ()), *player.get("known_hand", ())]
        if player.get("public_top") is True:
            visible.extend(player.get("known_top", ())[:1])
        for row in visible:
            if row.get("id") and row.get("cid") and row.get("n") != "?" and not row.get("fd"):
                rows[row["id"]] = (row.get("owner", seat), row)
    if not rows and not snapshot.get("stack"):
        return ()
    # A spell reference is distinct from its source and its controller can
    # differ from its owner. Skip copies and non-spell stack portraits.
    cards = {c.ref: c for c in session.state.cards.values() if c.ref in rows}
    stack = {item.ref: item for item in session.state.stack}
    for row in snapshot.get("stack", ()):
        item = stack.get(row.get("id"))
        if (item is not None and row.get("kind") == "spell" and row.get("cid")
                and row.get("n") != "?" and not row.get("fd")):
            card = session.state.cards.get(item.card_object_id)
            if card and card.zone == "stack" and card.owner == row.get("ctl"):
                cards[item.ref] = card
                rows[item.ref] = (card.owner, row)
    result = []
    for ref, (owner, row) in rows.items():
        card = cards.get(ref)
        if (not card or card.owner != owner or card.face_down or card.phased_out
                or card.permanent_composition is not None or card.shared_type_doors is not None
                or card.annotations.get("copy_overrides") or card.annotations.get("hidden_after_owner_left")):
            continue
        if card.zone == "hand" and not session.projector._card_visible(card, principal):
            continue
        if card.zone == "library":
            library = session.state.players[owner].zones["library"]
            resolver = session.projector.library_top_visibility_resolver
            if not library or library[-1] != card.object_id or resolver is None or not resolver(owner, None):
                continue
        if card.is_token:
            if ref in tokens:
                result.append((ref, owner, ("token", row.get("n"), tokens[ref])))
            continue
        if card.object_kind == "emblem":
            # The display owner resolves a real emblem only when the text agrees.
            if row.get("kind") != "emblem":
                continue
            try:
                emblem = session.card_db.lookup(row["n"], fuzzy=False)
            except KeyError:
                continue
            if emblem.layout == "emblem" and row["cid"] == emblem.oracle_id[:8]:
                result.append((ref, owner, (emblem.oracle_id, 0, None)))
            continue
        if row["cid"] != card.oracle_id[:8] or _registered_original(session, card) is None:
            continue
        face = row.get("face", 0)
        if type(face) is not int or face < 0:
            continue
        if card.active_face or face:
            with characteristic_read_frame(session.engine):
                if (session.projector._effective(card).get("face") or 0) != face:
                    continue
        p = row.get("printing") or {}
        edition = (p["set_code"], p["collector_number"], p.get("language")) if (
            p.get("set_code") and p.get("collector_number")) else None
        result.append((ref, owner, (card.oracle_id, face, edition or p.get("scryfall_id"))))
    return tuple(result)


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
    initial = _registered_original(session, card)
    if initial is None:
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
    return MatchArtworkSubject(card.owner, card.oracle_id, face, public=public,
                               other_visible_hand=other_visible_hand,
                               copy_number=_registered_copy(session.initial_checkpoint["state"]["cards"], initial))

_PENDING_ATTACKS = {
    "choose_attacking_token_destinations", "choose_fixed_attacking_token_destinations",
    "choose_myriad_token_destinations", "choose_redoubled_stormsinger_destinations",
}


def _pending_rows(effect, keys):
    """Retain the engine's slot keys, including gaps left by fixed recipients."""
    all_keys = effect.get("_token_ids")
    if not isinstance(all_keys, (list, tuple)) or not all(isinstance(key, str) for key in all_keys):
        return {}
    if list(effect.get("_pending_token_ids", all_keys)) != list(keys):
        return {}
    rows = effect.get("_preview_specs", ())
    if effect["op"] == "choose_redoubled_stormsinger_destinations":
        batch, counts = effect.get("batch", ()), effect.get("slot_counts", ())
        if len(batch) != len(counts):
            return {}
        rows = ({"quantity": count, "copy_of": item["source_ref"], "_attacking_group": "any", "tapped": True,
                 "copy_snapshot": item["copy_snapshot"]} for item, count in zip(batch, counts))
    wanted = set(keys)
    offset = 0
    assigned = {}
    for row in rows:
        group = row.get("_attacking_group")
        if group is None or (group == "any" and row.get("attacking") is not None):
            continue
        count = row.get("quantity", 1)
        if type(count) is not int or count < 0 or offset + count > len(all_keys):
            return {}
        for key in all_keys[offset:offset + count]:
            if key in wanted:
                assigned[key] = row
        offset += count
    return assigned if offset == len(all_keys) else {}


def _attacker_face(row, sources, effect):
    traits = row.get("characteristics") or {}
    source = row.get("copy_of")
    if source:
        card = sources.get(source)
        snapshot = row.get("copy_snapshot") or {}
        if not card or row.get("copy_source_zone", "battlefield") != "battlefield":
            return None
        if snapshot:
            if (snapshot.get("printed_name") != card.printed_name
                    or snapshot.get("oracle_id", card.oracle_id) != card.oracle_id):
                return None
            traits = {**snapshot.get("characteristics", {}), **traits}
        elif (effect.get("token_entry_version") == 7 and card.is_token
              and effect.get("populate_identity") == card.logical_object_id
              and effect.get("copy_of") == source):
            # Populate references a live token incarnation rather than saving a snapshot.
            traits = {**card.annotations.get("token_characteristics", {}), **traits}
        else:
            return None
        result = {"tok": 1, "n": card.printed_name, "copy_of": card.ref, "cid": card.oracle_id[:8]}
    else:
        name = row.get("name")
        if not isinstance(name, str) or not name or not traits.get("type_line"):
            return None
        result = {"tok": 1, "n": name, "art_key": token_art_key(
            traits["type_line"], traits.get("power"), traits.get("toughness"),
            traits.get("colors") or (), traits.get("keywords") or (),
        )}
    if row.get("tapped") is True:
        result["tap"] = 1
    for key, stat in (("p", "power"), ("q", "toughness")):
        value = traits.get(stat)
        if type(value) is int or isinstance(value, str) and value.lstrip("-").isdigit():
            result[key] = int(value)
    return result


def present_attacker_previews(context, decision, actor, cards, is_public, visible):
    """Only project offered slot faces. Never allocate a permanent or expose the saved model."""
    op = context.get("operation")
    if decision.kind != "semantic.choice" or not isinstance(op, str) or op not in _PENDING_ATTACKS or not context.get("destinations"):
        return
    effect = decision.continuation.get("effect") or {}
    if effect.get("op") != op or not actor or effect.get("_choice_actor", effect.get("player")) != actor:
        return
    actions = context.get("legal_actions") or ()
    if len(actions) != 1:
        return
    schema = actions[0].get("choice_schema") or {}
    if schema.get("field") != "attacking" or schema.get("shape") != "object_map":
        return
    keys = schema.get("legal_refs") or ()
    sources = {card.ref: card for card in cards if card.zone == "battlefield"
               and not card.face_down and not card.phased_out and not card.annotations.get("hidden_after_owner_left")
               and is_public(card) and visible(card)}
    try:
        rows = _pending_rows(effect, keys)
        if set(rows) != set(keys):
            return
        faces = {key: face for key, row in rows.items() if (face := _attacker_face(row, sources, effect))}
    except (AttributeError, KeyError, TypeError, ValueError):
        return
    if faces:
        context["attacker_previews"] = faces
