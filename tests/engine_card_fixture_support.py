"""Shared card placement, attachment, and lightweight sink fixture helpers for tests."""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any, Literal, Sequence

from quorune.model import CardInstance, Event, GameConfig, GameState, IdentitySnapshot, PlayerState

if TYPE_CHECKING:
    from quorune.carddb import CardDatabase, CardRecord
    from quorune.engine import CommanderEngine

_PUBLIC_ZONES = frozenset({"battlefield", "graveyard", "exile", "command", "stack"})
_PRIVATE_ZONES = frozenset({"hand", "library", "graveyard", "exile"})

KeyByMode = Literal["object_id", "ref"]
ZoneOwnerMode = Literal["owner", "controller", "bf_controller", "private_owner", "library_owner", "glh_owner"]
ZoneStorageMode = Literal[
    "zones_setdefault",
    "zones_if_present",
    "zones_strict",
    "zones_get_list",
    "attr_if_present",
    "non_stack_strict",
    "none",
]


def _insert_entry_key(bucket: list[str], entry_key: str, *, dedup: bool = False, insert_front: bool = False) -> None:
    if dedup and entry_key in bucket:
        return
    if insert_front:
        bucket.insert(0, entry_key)
    else:
        bucket.append(entry_key)


def seat_for_zone(owner: str, controller: str, zone: str, mode: ZoneOwnerMode = "owner") -> str:
    if mode == "owner":
        return owner
    if mode == "controller":
        return controller
    if mode == "bf_controller":
        return controller if zone == "battlefield" else owner
    if mode == "private_owner":
        return owner if zone in _PRIVATE_ZONES else controller
    if mode == "library_owner":
        return owner if zone == "library" else controller
    if mode == "glh_owner":
        return owner if zone in {"graveyard", "library", "hand"} else controller
    raise ValueError(f"Unsupported zone_owner_mode: {mode!r}")


_resolve_zone_seat = seat_for_zone


def _build_card_instance(
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict[str, Any] | None = None,
    counters: dict[str, int] | None = None,
    tapped: bool = False,
    phased_out: bool = False,
    is_token: bool = False,
    is_commander: bool = False,
    face_down: bool = False,
    attacking: bool | str | None = False,
    marked_damage: int = 0,
    zone_change_counter: int | None = None,
    zone_timestamp: int | None = None,
    entered_battlefield_turn_sequence: int | None = None,
    acquired_control_turn_count: int | None = None,
    active_face: str | None = None,
    initial_identity: Any = None,
    known_to: Sequence[str] | None = None,
    revealed_to: Sequence[str] | None = None,
    temporary_keywords: Sequence[str] | None = None,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    card_kwargs: dict[str, Any] = {
        "object_id": object_id,
        "ref": ref,
        "oracle_id": oracle_id,
        "printed_name": printed_name,
        "marked_damage": marked_damage,
        "annotations": dict(annotations or {}),
        "zone": zone,
        "owner": owner,
        "controller": ctrl,
    }
    if tapped:
        card_kwargs["tapped"] = tapped
    if phased_out:
        card_kwargs["phased_out"] = phased_out
    if is_token:
        card_kwargs["is_token"] = is_token
    if is_commander:
        card_kwargs["is_commander"] = is_commander
    if counters is not None:
        card_kwargs["counters"] = dict(counters)
    if zone_change_counter is not None:
        card_kwargs["zone_change_counter"] = zone_change_counter
    if zone_timestamp is not None:
        card_kwargs["zone_timestamp"] = zone_timestamp
    if entered_battlefield_turn_sequence is not None:
        card_kwargs["entered_battlefield_turn_sequence"] = entered_battlefield_turn_sequence
    if acquired_control_turn_count is not None:
        card_kwargs["acquired_control_turn_count"] = acquired_control_turn_count
    if active_face is not None:
        card_kwargs["active_face"] = active_face
    if initial_identity is not None:
        card_kwargs["initial_identity"] = initial_identity
    if known_to is not None:
        card_kwargs["known_to"] = list(known_to)
    if revealed_to is not None:
        card_kwargs["revealed_to"] = list(revealed_to)
    if temporary_keywords is not None:
        card_kwargs["temporary_keywords"] = list(temporary_keywords)
    if face_down:
        card_kwargs["face_down"] = face_down
    if isinstance(attacking, str) or attacking is None:
        card_kwargs["attacking"] = attacking
    return CardInstance(**card_kwargs)


def place_card_only(state: Any, card: CardInstance, *, key_by: KeyByMode = "object_id") -> CardInstance:
    entry_key = card.ref if key_by == "ref" else card.object_id
    state.cards[entry_key] = card
    return card


def place_zone_card(
    state: Any,
    card: CardInstance,
    *,
    seat: str,
    strict: bool = False,
    if_present: bool = False,
    skip_stack: bool = False,
    dedup: bool = False,
    insert_front: bool = False,
    key_by: KeyByMode = "object_id",
) -> CardInstance:
    entry_key = card.ref if key_by == "ref" else card.object_id
    state.cards[entry_key] = card
    zone = card.zone
    if skip_stack and zone == "stack":
        return card
    if strict:
        _insert_entry_key(state.players[seat].zones[zone], entry_key, dedup=dedup, insert_front=insert_front)
        return card
    if if_present:
        player = state.players[seat]
        if zone in player.zones:
            _insert_entry_key(player.zones[zone], entry_key, dedup=dedup, insert_front=insert_front)
        return card
    player = state.players.get(seat) if hasattr(state.players, "get") else state.players[seat]
    if player is not None:
        _insert_entry_key(player.zones.setdefault(zone, []), entry_key, dedup=dedup, insert_front=insert_front)
    return card


def place_attr_zone_card(
    state: Any,
    card: CardInstance,
    *,
    seat: str,
    use_zones_get: bool = False,
    dedup: bool = False,
    insert_front: bool = False,
    key_by: KeyByMode = "object_id",
) -> CardInstance:
    entry_key = card.ref if key_by == "ref" else card.object_id
    state.cards[entry_key] = card
    player = state.players[seat]
    bucket = player.zones.get(card.zone) if use_zones_get else getattr(player, card.zone, None)
    if isinstance(bucket, list):
        _insert_entry_key(bucket, entry_key, dedup=dedup, insert_front=insert_front)
    return card


def place_state_card(
    state: Any,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    annotations: dict[str, Any] | None = None,
    marked_damage: int = 0,
    tapped: bool = False,
    phased_out: bool = False,
    is_token: bool = False,
    is_commander: bool = False,
    counters: dict[str, int] | None = None,
    zone_change_counter: int | None = None,
    zone_timestamp: int | None = None,
    entered_battlefield_turn_sequence: int | None = None,
    acquired_control_turn_count: int | None = None,
    known_to: Sequence[str] | None = None,
    revealed_to: Sequence[str] | None = None,
    face_down: bool = False,
    attacking: bool | str | None = False,
    key_by: KeyByMode = "object_id",
    zone_owner_mode: ZoneOwnerMode = "owner",
    zone_storage: ZoneStorageMode = "zones_setdefault",
    dedup_zone: bool = False,
    insert_front: bool = False,
    copy_counters_direct: bool = False,
    assign_annotations_after: bool = False,
    set_tapped_after: bool = False,
    set_attacking_after: bool = False,
    str_object_id: bool = False,
) -> CardInstance:
    ctrl = controller if controller is not None else owner
    oid = str(object_id) if str_object_id else object_id
    ann = dict(annotations or {})
    card = _build_card_instance(
        object_id=oid,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        zone=zone,
        owner=owner,
        controller=ctrl,
        annotations={} if assign_annotations_after else ann,
        counters=None if copy_counters_direct else counters,
        tapped=False if set_tapped_after else tapped,
        phased_out=phased_out,
        is_token=is_token,
        is_commander=is_commander,
        face_down=face_down,
        attacking=False if set_attacking_after else attacking,
        marked_damage=marked_damage,
        zone_change_counter=zone_change_counter,
        zone_timestamp=zone_timestamp,
        entered_battlefield_turn_sequence=entered_battlefield_turn_sequence,
        acquired_control_turn_count=acquired_control_turn_count,
        known_to=known_to,
        revealed_to=revealed_to,
    )
    if assign_annotations_after:
        card.annotations = ann
    if copy_counters_direct and counters is not None:
        card.counters = dict(counters)
    if set_tapped_after:
        card.tapped = tapped
    if set_attacking_after and attacking:
        card.attacking = True

    if zone_storage == "none":
        return place_card_only(state, card, key_by=key_by)
    zone_seat = seat_for_zone(owner, ctrl, zone, zone_owner_mode)
    if zone_storage in {"attr_if_present", "zones_get_list"}:
        return place_attr_zone_card(
            state,
            card,
            seat=zone_seat,
            use_zones_get=(zone_storage == "zones_get_list"),
            dedup=dedup_zone,
            insert_front=insert_front,
            key_by=key_by,
        )
    if zone_storage in {"zones_strict", "non_stack_strict"}:
        return place_zone_card(
            state,
            card,
            seat=zone_seat,
            strict=True,
            skip_stack=(zone_storage == "non_stack_strict"),
            dedup=dedup_zone,
            insert_front=insert_front,
            key_by=key_by,
        )
    if zone_storage == "zones_if_present":
        return place_zone_card(
            state,
            card,
            seat=zone_seat,
            if_present=True,
            dedup=dedup_zone,
            insert_front=insert_front,
            key_by=key_by,
        )
    if zone_storage == "zones_setdefault":
        return place_zone_card(
            state,
            card,
            seat=zone_seat,
            dedup=dedup_zone,
            insert_front=insert_front,
            key_by=key_by,
        )
    raise ValueError(f"Unsupported zone_storage mode: {zone_storage!r}")


def attach_engine_record_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    object_id: str | None = None,
    seq_attr: str | None = None,
    id_format: str = "{seq:06d}",
    ref: str | None = None,
    ref_suffix_mode: Literal["seq", "id_prefix6", "id_prefix8", "id_prefix10", "id_suffix6", "full_id", "seq4"] = "seq",
    ref_slug_mode: Literal["regex", "simple"] = "regex",
    owner: str | None = None,
    is_token: bool = False,
    is_commander: bool = False,
    commander_designation_id: str | None = None,
    object_kind: str | None = None,
    active_face: str | None = None,
    tapped: bool = False,
    face_down: bool = False,
    face_down_method: str | None = None,
    entered_this_turn: bool = False,
    entered_turn: int | None = None,
    acquired_turn_count: int | None = None,
    counters: dict[str, int] | None = None,
    attached_to: str | None = None,
    phased_out: bool = False,
    marked_damage: int = 0,
    public_zones: frozenset[str] = _PUBLIC_ZONES,
    require_zone: bool = False,
    morph_face_down: bool = False,
    non_bf_entered_seq: int | None = None,
    library_to_top: bool | None = None,
    zone_seat_is_controller_on_bf: bool = False,
) -> CardInstance:
    seq = 0
    if object_id is None:
        assert seq_attr is not None, "object_id or seq_attr is required"
        seq = getattr(engine, seq_attr, 0) + 1
        setattr(engine, seq_attr, seq)
        oid = id_format.format(seq=seq)
    else:
        oid = object_id

    owner_seat = owner or seat
    if ref is not None:
        card_ref = ref
    else:
        if ref_slug_mode == "simple":
            slug = record.name.lower().replace(" ", "-").replace(",", "")
        else:
            slug = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
        suffix_map = {
            "id_prefix6": oid[:6],
            "id_prefix8": oid[:8],
            "id_prefix10": oid[:10],
            "id_suffix6": oid[-6:],
            "full_id": oid,
            "seq4": f"{seq:04d}",
        }
        suffix = suffix_map.get(ref_suffix_mode, f"{seq:06d}")
        card_ref = f"{owner_seat if ref_suffix_mode in {'id_suffix6', 'id_prefix8'} else seat}-{slug}-{suffix}"

    is_public = zone in public_zones and not face_down
    if entered_turn is not None:
        entered_seq: int | None = entered_turn
    elif zone == "battlefield" and entered_this_turn:
        entered_seq = engine.state.turn_sequence
    elif zone == "battlefield":
        entered_seq = max(0, engine.state.turn_sequence - 1)
    else:
        entered_seq = non_bf_entered_seq
    card_kwargs: dict[str, Any] = {
        "initial_identity": IdentitySnapshot.capture(record),
        "object_id": oid,
        "ref": card_ref,
        "oracle_id": record.oracle_id,
        "printed_name": record.name,
        "owner": owner_seat,
        "controller": seat,
        "zone": zone,
        "is_token": is_token,
        "tapped": tapped,
        "face_down": face_down,
        "attached_to": attached_to,
        "phased_out": phased_out,
        "marked_damage": marked_damage,
        "known_to": list(engine.seats) if is_public else [owner_seat],
        "revealed_to": list(engine.seats) if is_public else [],
        "entered_battlefield_turn_sequence": entered_seq,
    }
    if is_commander:
        card_kwargs["is_commander"] = is_commander
    if commander_designation_id is not None:
        card_kwargs["commander_designation_id"] = commander_designation_id
    if object_kind is not None:
        card_kwargs["object_kind"] = object_kind
    if active_face is not None:
        card_kwargs["active_face"] = active_face
    if counters is not None:
        card_kwargs["counters"] = dict(counters)
    if acquired_turn_count is not None:
        card_kwargs["acquired_control_turn_count"] = acquired_turn_count
    card = CardInstance(**card_kwargs)
    if face_down and (morph_face_down or face_down_method is not None):
        _apply_face_down_annotations(engine, card, oid, face_down_method=face_down_method, default_morph=morph_face_down)
    engine.state.cards[oid] = card
    zone_seat = seat if (zone_seat_is_controller_on_bf and zone == "battlefield") else owner_seat
    zones = engine.state.players[zone_seat].zones
    if require_zone and zone != "stack":
        bucket = zones[zone]
    elif zone in zones:
        bucket = zones[zone]
    else:
        return card
    if zone == "library" and library_to_top is False:
        bucket.insert(0, oid)
    else:
        bucket.append(oid)
    return card


_NON_OWNER_ZONES = frozenset({"battlefield", "stack"})


def attach_battlefield_card(
    engine: CommanderEngine,
    record: CardRecord,
    controller: str,
    *,
    owner: str | None = None,
    object_id: str | None = None,
    seq_attr: str | None = None,
    id_format: str = "{seq:06d}",
    ref: str | None = None,
    ref_suffix_mode: Literal["seq", "id_prefix6", "id_prefix8", "id_prefix10", "id_suffix6", "full_id", "seq4"] = "seq",
    ref_slug_mode: Literal["regex", "simple"] = "regex",
    is_token: bool = False,
    is_commander: bool = False,
    commander_designation_id: str | None = None,
    object_kind: str | None = None,
    active_face: str | None = None,
    tapped: bool = False,
    face_down: bool = False,
    face_down_method: str | None = None,
    entered_this_turn: bool = False,
    entered_turn: int | None = None,
    acquired_turn_count: int | None = None,
    counters: dict[str, int] | None = None,
    attached_to: str | None = None,
    phased_out: bool = False,
    marked_damage: int = 0,
    public_zones: frozenset[str] = _PUBLIC_ZONES,
    require_zone: bool = False,
    morph_face_down: bool = False,
) -> CardInstance:
    """Attach a ``CardRecord`` to ``battlefield``, always indexing under ``controller``."""
    return attach_engine_record_card(
        engine,
        record,
        controller,
        "battlefield",
        object_id=object_id,
        seq_attr=seq_attr,
        id_format=id_format,
        ref=ref,
        ref_suffix_mode=ref_suffix_mode,
        ref_slug_mode=ref_slug_mode,
        owner=owner,
        is_token=is_token,
        is_commander=is_commander,
        commander_designation_id=commander_designation_id,
        object_kind=object_kind,
        active_face=active_face,
        tapped=tapped,
        face_down=face_down,
        face_down_method=face_down_method,
        entered_this_turn=entered_this_turn,
        entered_turn=entered_turn,
        acquired_turn_count=acquired_turn_count,
        counters=counters,
        attached_to=attached_to,
        phased_out=phased_out,
        marked_damage=marked_damage,
        public_zones=public_zones,
        require_zone=require_zone,
        morph_face_down=morph_face_down,
        zone_seat_is_controller_on_bf=True,
    )


def attach_owner_zone_card(
    engine: CommanderEngine,
    record: CardRecord,
    owner: str,
    zone: str,
    *,
    controller: str | None = None,
    object_id: str | None = None,
    seq_attr: str | None = None,
    id_format: str = "{seq:06d}",
    ref: str | None = None,
    ref_suffix_mode: Literal["seq", "id_prefix6", "id_prefix8", "id_prefix10", "id_suffix6", "full_id", "seq4"] = "seq",
    ref_slug_mode: Literal["regex", "simple"] = "regex",
    is_token: bool = False,
    is_commander: bool = False,
    commander_designation_id: str | None = None,
    object_kind: str | None = None,
    active_face: str | None = None,
    tapped: bool = False,
    face_down: bool = False,
    face_down_method: str | None = None,
    entered_turn: int | None = None,
    acquired_turn_count: int | None = None,
    counters: dict[str, int] | None = None,
    attached_to: str | None = None,
    phased_out: bool = False,
    marked_damage: int = 0,
    public_zones: frozenset[str] = _PUBLIC_ZONES,
    require_zone: bool = False,
    morph_face_down: bool = False,
    non_bf_entered_seq: int | None = None,
    library_to_top: bool | None = None,
) -> CardInstance:
    """Attach a ``CardRecord`` to an owner-indexed zone (rejects ``battlefield`` and ``stack``)."""
    if zone in _NON_OWNER_ZONES:
        raise ValueError(
            f"attach_owner_zone_card rejects zone={zone!r}; "
            "use attach_battlefield_card for 'battlefield' or attach_engine_record_card for 'stack'"
        )
    return attach_engine_record_card(
        engine,
        record,
        controller if controller is not None else owner,
        zone,
        object_id=object_id,
        seq_attr=seq_attr,
        id_format=id_format,
        ref=ref,
        ref_suffix_mode=ref_suffix_mode,
        ref_slug_mode=ref_slug_mode,
        owner=owner,
        is_token=is_token,
        is_commander=is_commander,
        commander_designation_id=commander_designation_id,
        object_kind=object_kind,
        active_face=active_face,
        tapped=tapped,
        face_down=face_down,
        face_down_method=face_down_method,
        entered_turn=entered_turn,
        acquired_turn_count=acquired_turn_count,
        counters=counters,
        attached_to=attached_to,
        phased_out=phased_out,
        marked_damage=marked_damage,
        public_zones=public_zones,
        require_zone=require_zone,
        morph_face_down=morph_face_down,
        non_bf_entered_seq=non_bf_entered_seq,
        library_to_top=library_to_top,
        zone_seat_is_controller_on_bf=False,
    )


def _apply_face_down_annotations(
    engine: CommanderEngine,
    card: CardInstance,
    object_id: str,
    *,
    face_down_method: str | None = None,
    default_morph: bool = False,
) -> None:
    from quorune.manifest import CLOAK_MARKER, MANIFEST_MARKER
    from quorune.morph import (
        MORPH_FACE_DOWN_ANNOTATION,
        MORPH_METHOD_ANNOTATION,
        face_down_characteristics,
        morph_face_down_annotation,
    )

    if face_down_method is None:
        if default_morph:
            card.annotations[MANIFEST_MARKER] = {"schema_version": 1}
            card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
        return
    if face_down_method == "manifest":
        card.annotations[MANIFEST_MARKER] = {"schema_version": 1}
        card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
    elif face_down_method == "cloak":
        card.annotations[CLOAK_MARKER] = {"schema_version": 1}
        card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("cloak")
    else:
        from quorune.compiled_morph import compiled_fixed_mana_face_down_method_spec

        card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics(face_down_method)
        engine.state.cards[object_id] = card
        spec = compiled_fixed_mana_face_down_method_spec(engine, card, method=face_down_method)
        if spec is not None:
            card.annotations[MORPH_METHOD_ANNOTATION] = morph_face_down_annotation(spec)
        else:
            card.annotations[MANIFEST_MARKER] = {"schema_version": 1}
            card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")


def make_namespace_card_sink(
    cards: Sequence[CardInstance] | None = None,
    *,
    seats: tuple[str, str] = ("p1", "p2"),
    active_player: str = "p1",
    turn_sequence: int = 1,
    lives: dict[str, int] | None = None,
    stack: Sequence[Any] | None = None,
    include_phase: bool = False,
    include_active_seat: bool = False,
    include_turn_number: bool = False,
    with_log: bool = False,
    card_db: CardDatabase | None = None,
    expose_actor: bool = True,
) -> SimpleNamespace:
    life_map = lives or {}
    players: dict[str, PlayerState] = {}
    for seat in seats:
        kwargs: dict[str, Any] = {"seat": seat, "name": seat, "in_game": True}
        if seat in life_map:
            kwargs["life"] = life_map[seat]
        players[seat] = PlayerState(**kwargs)

    card_map: dict[str, CardInstance] = {}
    for card in cards or ():
        card_map[card.object_id] = card
        seat = card.controller if card.zone == "battlefield" else card.owner
        player = players.get(seat)
        if player is not None:
            if card.zone == "battlefield":
                player.zones["battlefield"].append(card.object_id)
            else:
                player.zones.setdefault(card.zone, []).append(card.object_id)

    state_kwargs: dict[str, Any] = {
        "players": players,
        "cards": card_map,
        "events": [],
        "annotations": [],
        "turn_order": list(seats),
        "active_player": active_player,
        "turn_sequence": turn_sequence,
        "turn_history": SimpleNamespace(schema_version=1, turn_sequence=turn_sequence),
    }
    state_kwargs["stack"] = list(stack or ())
    if include_active_seat:
        state_kwargs["active_seat"] = active_player
    if include_turn_number:
        state_kwargs["turn_number"] = turn_sequence
    if include_phase:
        state_kwargs["revision"] = 1
        state_kwargs["phase"] = "main1"
        state_kwargs["step"] = "main1"

    state = SimpleNamespace(**state_kwargs)
    sink_kwargs: dict[str, Any] = {"state": state, "card_db": card_db}
    if expose_actor:
        sink_kwargs["actor"] = active_player
    if with_log:
        def _log(actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
            state.events.append(
                Event(
                    event_id=len(state.events) + 1,
                    revision=getattr(state, "revision", 1),
                    turn_sequence=state.turn_sequence,
                    active_player=state.active_player,
                    phase=getattr(state, "phase", "main1"),
                    step=getattr(state, "step", "main1"),
                    actor=actor,
                    code=code,
                    summary=summary,
                    details=dict(details),
                )
            )
        sink_kwargs["_log"] = _log
    return SimpleNamespace(**sink_kwargs)


def make_gamestate_card_sink(
    cards: Sequence[CardInstance],
    *,
    game_id: str,
    seats: tuple[str, ...] = ("p1", "p2"),
    active_player: str = "p1",
    turn_sequence: int = 1,
    card_db: CardDatabase | None = None,
    mana_pool_p1: dict[str, int] | None = None,
    with_log: bool = True,
) -> SimpleNamespace:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    for player in players.values():
        for zone in ("library", "hand", "battlefield", "graveyard", "exile", "stack"):
            player.zones.setdefault(zone, [])
    if mana_pool_p1 is not None and seats:
        players[seats[0]].mana_pool = dict(mana_pool_p1)

    card_map: dict[str, CardInstance] = {}
    for card in cards:
        card_map[card.object_id] = card
        players[card.owner].zones.setdefault(card.zone, []).append(card.object_id)

    state = GameState(
        game_id=game_id,
        config=GameConfig(),
        players=players,
        turn_order=list(seats),
        cards=card_map,
        deck_names={seat: f"d{idx + 1}" for idx, seat in enumerate(seats)},
        commander_oracle_ids={seat: () for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.turn_sequence = turn_sequence

    sink_kwargs: dict[str, Any] = {"state": state, "card_db": card_db}
    if with_log:
        def _log(actor: str, code: str, summary: str, details: dict[str, object]) -> None:
            state.events.append(
                Event(
                    event_id=len(state.events) + 1,
                    revision=0,
                    turn_sequence=state.turn_sequence,
                    active_player=active_player,
                    phase="main1",
                    step="main1",
                    actor=actor,
                    code=code,
                    summary=summary,
                    details=dict(details),
                )
            )
        sink_kwargs["_log"] = _log
    return SimpleNamespace(**sink_kwargs)


def make_namespace_state(
    *,
    seats: Sequence[str] = ("p1", "p2"),
    cards: Sequence[CardInstance] | dict[str, CardInstance] | None = None,
    lives: dict[str, int] | None = None,
    in_game: dict[str, bool] | None = None,
    player_names: dict[str, str] | None = None,
    mana_pools: dict[str, dict[str, int]] | None = None,
    zone_names: Sequence[str] = (),
    replace_zones: bool = False,
    init_stats: bool = False,
    zone_owner_mode: ZoneOwnerMode = "owner",
    active_player: str | None = None,
    turn_sequence: int | None = None,
    turn_number: int | None = None,
    phase: str | None = None,
    step: str | None = None,
    revision: int | None = None,
    include_stack: bool = False,
    include_annotations: bool = True,
    combat: Any = None,
    include_combat: bool = False,
    turn_order_as_tuple: bool = False,
    turn_history: Any = None,
    extra: dict[str, Any] | None = None,
) -> SimpleNamespace:
    players: dict[str, PlayerState] = {}
    for seat in seats:
        kwargs: dict[str, Any] = {
            "seat": seat,
            "name": (player_names or {}).get(seat, seat),
            "in_game": (in_game or {}).get(seat, True),
        }
        if lives and seat in lives:
            kwargs["life"] = lives[seat]
        if mana_pools and seat in mana_pools:
            kwargs["mana_pool"] = dict(mana_pools[seat])
        player = PlayerState(**kwargs)
        if replace_zones:
            player.zones = {zone: [] for zone in zone_names}
        else:
            for zone in zone_names:
                player.zones.setdefault(zone, [])
        if init_stats or not isinstance(getattr(player, "stats", None), dict):
            player.stats = {}
        if mana_pools is not None and not isinstance(getattr(player, "mana_pool", None), dict):
            player.mana_pool = {}
        players[seat] = player

    if isinstance(cards, dict):
        card_map: dict[str, CardInstance] = dict(cards)
    else:
        card_map = {}
        for card in cards or ():
            card_map[card.object_id] = card
            zone_seat = _resolve_zone_seat(card.owner, card.controller, card.zone, zone_owner_mode)
            players[zone_seat].zones.setdefault(card.zone, []).append(card.object_id)

    state_kwargs: dict[str, Any] = {
        "players": players,
        "cards": card_map,
        "events": [],
        "turn_order": tuple(seats) if turn_order_as_tuple else list(seats),
    }
    if include_annotations:
        state_kwargs["annotations"] = []
    if active_player is not None:
        state_kwargs["active_player"] = active_player
    if turn_sequence is not None:
        state_kwargs["turn_sequence"] = turn_sequence
    if turn_number is not None:
        state_kwargs["turn_number"] = turn_number
    if phase is not None:
        state_kwargs["phase"] = phase
    if step is not None:
        state_kwargs["step"] = step
    if revision is not None:
        state_kwargs["revision"] = revision
    if include_stack:
        state_kwargs["stack"] = []
    if include_combat:
        state_kwargs["combat"] = combat
    if turn_history is not None:
        state_kwargs["turn_history"] = turn_history
    if extra:
        state_kwargs.update(extra)
    return SimpleNamespace(**state_kwargs)


def make_gamestate(
    *,
    game_id: str,
    seats: Sequence[str] = ("p1", "p2"),
    players: dict[str, PlayerState] | None = None,
    player_names: dict[str, str] | None = None,
    player_poison: dict[str, int] | None = None,
    zone_names: Sequence[str] = (),
    replace_zones: bool = False,
    seed: int | None = None,
    deck_prefix: str = "d",
    deck_names: dict[str, str] | None = None,
    commander_empty: type[list[Any]] | type[tuple[Any, ...]] = tuple,
    turn_order_as_tuple: bool = False,
    turn_sequence: int | None = None,
    active_player: str | None = None,
    init_stack: bool = False,
    init_events: bool = False,
) -> GameState:
    if players is None:
        players = {}
        for seat in seats:
            kwargs: dict[str, Any] = {
                "seat": seat,
                "name": (player_names or {}).get(seat, seat),
                "in_game": True,
            }
            if player_poison and seat in player_poison:
                kwargs["poison"] = player_poison[seat]
            player = PlayerState(**kwargs)
            if replace_zones:
                player.zones = {zone: [] for zone in zone_names}
            else:
                for zone in zone_names:
                    player.zones.setdefault(zone, [])
            players[seat] = player
    config = GameConfig() if seed is None else GameConfig(seed=seed)
    names = deck_names if deck_names is not None else {seat: f"{deck_prefix}{idx + 1}" for idx, seat in enumerate(seats)}
    state = GameState(
        game_id=game_id,
        config=config,
        players=players,
        turn_order=tuple(seats) if turn_order_as_tuple else list(seats),
        cards={},
        deck_names=names,
        commander_oracle_ids={seat: commander_empty() for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    if turn_sequence is not None:
        state.turn_sequence = turn_sequence
    if active_player is not None:
        state.active_player = active_player
    if init_stack:
        state.stack = []
    if init_events:
        state.events = []
    return state


def make_combat_card_ns(
    object_id: str,
    controller: str,
    *,
    zone: str = "battlefield",
    ref: str | None = None,
    logical_object_id: str | None = None,
    attacking: str | None = None,
    blocking: str | None = None,
    phased_out: bool = False,
    include_object_kind: bool = True,
    include_owner: bool = True,
    include_face_down: bool = False,
    include_battle_protector: bool = False,
    battle_protector: str | None = None,
    include_annotations: bool = False,
    type_line: str | None = None,
    include_keywords: bool = False,
) -> SimpleNamespace:
    kwargs: dict[str, Any] = {
        "object_id": object_id,
        "controller": controller,
        "zone": zone,
        "ref": ref or f"C:{object_id}",
        "logical_object_id": logical_object_id or f"{object_id}@1",
        "attacking": attacking,
        "blocking": blocking,
        "phased_out": phased_out,
    }
    if include_object_kind:
        kwargs["object_kind"] = "card"
    if include_owner:
        kwargs["owner"] = controller
    if include_face_down:
        kwargs["face_down"] = False
    if include_battle_protector:
        kwargs["battle_protector"] = battle_protector
    if include_annotations:
        kwargs["annotations"] = {}
    if type_line is not None:
        kwargs["type_line"] = type_line
    if include_keywords:
        kwargs["keywords"] = ()
    return SimpleNamespace(**kwargs)


def build_card_instance(
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    owner: str,
    *,
    controller: str | None = None,
    zone: str = "battlefield",
    marked_damage: int = 0,
    tapped: bool = False,
    phased_out: bool = False,
    renowned: bool = False,
    is_token: bool = False,
    face_down: bool = False,
    attached_to: str | None = None,
    attachments: Sequence[str] | None = None,
    object_kind: str | None = None,
    zone_change_counter: int | None = None,
    zone_timestamp: int | None = None,
    known_to: Sequence[str] | None = None,
    revealed_to: Sequence[str] | None = None,
    counters: dict[str, int] | None = None,
    annotations: dict[str, Any] | None = None,
    temporary_keywords: Sequence[str] | None = None,
    type_line: str | None = None,
    power: str | int | None = None,
    toughness: str | int | None = None,
    loyalty: str | None = None,
    mana_cost: str | None = None,
    mana_value: int | None = None,
    keywords: Sequence[str] | None = None,
    colors: Sequence[str] | None = None,
    ann_phased_out: bool = False,
    ann_mode: Literal["update", "setdefault"] = "update",
) -> CardInstance:
    ann = dict(annotations) if annotations else {}
    entries: tuple[tuple[str, Any], ...] = (
        ("type_line", type_line),
        ("power", power),
        ("toughness", toughness),
        ("loyalty", loyalty),
        ("mana_cost", mana_cost),
        ("mana_value", mana_value),
        ("keywords", list(keywords) if keywords is not None else None),
        ("colors", list(colors) if colors is not None else None),
    )
    for key, val in entries:
        if val is None:
            continue
        if ann_mode == "setdefault":
            ann.setdefault(key, val)
        else:
            ann[key] = val
    if ann_phased_out:
        ann["phased_out"] = True

    card_kwargs: dict[str, Any] = {
        "object_id": object_id,
        "ref": ref,
        "oracle_id": oracle_id,
        "printed_name": printed_name,
        "owner": owner,
        "controller": owner if controller is None else controller,
        "zone": zone,
        "marked_damage": marked_damage,
        "annotations": ann,
        "tapped": tapped,
        "phased_out": phased_out,
        "renowned": renowned,
        "is_token": is_token,
        "face_down": face_down,
        "attached_to": attached_to,
    }
    if attachments is not None:
        card_kwargs["attachments"] = list(attachments)
    if object_kind is not None:
        card_kwargs["object_kind"] = object_kind
    if zone_change_counter is not None:
        card_kwargs["zone_change_counter"] = zone_change_counter
    if zone_timestamp is not None:
        card_kwargs["zone_timestamp"] = zone_timestamp
    if known_to is not None:
        card_kwargs["known_to"] = list(known_to)
    if revealed_to is not None:
        card_kwargs["revealed_to"] = list(revealed_to)
    if counters is not None:
        card_kwargs["counters"] = dict(counters)
    if temporary_keywords is not None:
        card_kwargs["temporary_keywords"] = list(temporary_keywords)
    return CardInstance(**card_kwargs)


def make_object_query_row(
    ref: str,
    *,
    object_id: str | None = None,
    logical_object_id: str | None = None,
    printed_name: str | None = None,
    owner: str = "A",
    controller: str = "A",
    zone: str = "battlefield",
    types: Sequence[str] = (),
    subtypes: Sequence[str] | None = None,
    colors: Sequence[str] | None = None,
    keywords: Sequence[str] | None = None,
    token: bool | None = None,
    phased_out: bool | None = None,
    counters: dict[str, int] | None = None,
    entered_this_turn: bool | None = None,
    attached_to_ref: str | None = None,
    include_attached_to_ref: bool = False,
    include_logical_id: bool = True,
) -> Any:
    from quorune.object_query import ObjectQueryResult

    kwargs: dict[str, Any] = {
        "object_id": object_id if object_id is not None else f"object:{ref}",
        "ref": ref,
        "printed_name": printed_name if printed_name is not None else ref,
        "owner": owner,
        "controller": controller,
        "zone": zone,
        "types": tuple(types),
    }
    if include_logical_id:
        kwargs["logical_object_id"] = logical_object_id if logical_object_id is not None else f"logical:{ref}"
    if subtypes is not None:
        kwargs["subtypes"] = tuple(subtypes)
    if colors is not None:
        kwargs["colors"] = tuple(colors)
    if keywords is not None:
        kwargs["keywords"] = tuple(keywords)
    if token is not None:
        kwargs["token"] = token
    if phased_out is not None:
        kwargs["phased_out"] = phased_out
    if counters is not None:
        kwargs["counters"] = dict(counters)
    if entered_this_turn is not None:
        kwargs["entered_this_turn"] = entered_this_turn
    if include_attached_to_ref or attached_to_ref is not None:
        kwargs["attached_to_ref"] = attached_to_ref
    return ObjectQueryResult(**kwargs)


def make_damage_replaceable_event(
    *,
    event_id: str,
    affected_player: str,
    target: str,
    target_kind: str = "player",
    source_controller: str = "A",
    amount: int = 3,
    combat: bool = False,
    unpreventable: bool = False,
    extra_payload: dict[str, Any] | None = None,
) -> Any:
    from quorune.replacement import ReplaceableEvent

    payload: dict[str, Any] = {
        "source_controller": source_controller,
        "target": target,
        "target_kind": target_kind,
        "amount": amount,
        "combat": combat,
        "unpreventable": unpreventable,
    }
    if extra_payload:
        payload.update(extra_payload)
    return ReplaceableEvent(
        event_id=event_id,
        kind="damage",
        affected_player=affected_player,
        payload=payload,
    )


def make_event_log_host(
    state: Any,
    *,
    revision_mode: Literal["state", "event_id", "zero"] = "state",
    active_player_mode: Literal["state_or_actor", "actor"] = "state_or_actor",
    phase: str | None = "main1",
    step: str = "main1",
    include_active_seats: bool = False,
    include_card_db_none: bool = False,
    include_turn_sequence: bool = False,
    include_card_type_line: bool = False,
) -> SimpleNamespace:
    def _log(actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        event_id = len(state.events) + 1
        if revision_mode == "event_id":
            revision = event_id
        elif revision_mode == "zero":
            revision = 0
        else:
            revision = int(getattr(state, "revision", 0) or 0)
        active = actor if active_player_mode == "actor" else str(getattr(state, "active_player", None) or actor)
        ev_phase = str(getattr(state, "phase", "main1")) if phase is None else phase
        ev_step = str(getattr(state, "step", "main1")) if step is None else step
        state.events.append(
            Event(
                event_id=event_id,
                revision=revision,
                turn_sequence=int(getattr(state, "turn_sequence", 0) or 0),
                active_player=active,
                phase=ev_phase,
                step=ev_step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    kwargs: dict[str, Any] = {"state": state, "_log": _log}
    if include_active_seats:
        kwargs["active_seats"] = tuple(seat for seat, ps in state.players.items() if ps.in_game)
    if include_card_db_none:
        kwargs["card_db"] = None
    if include_turn_sequence:
        kwargs["turn_sequence"] = state.turn_sequence
    if include_card_type_line:
        kwargs["card_type_line"] = lambda card: (getattr(card, "annotations", None) or {}).get("type_line", "")
    return SimpleNamespace(**kwargs)


def make_simple_move_sink(
    cards: Sequence[CardInstance],
    active_seat: str = "p1",
    *,
    turn_sequence: int = 1,
    include_annotations: bool = False,
    libraries: dict[str, list[str]] | None = None,
) -> SimpleNamespace:
    players = {
        "p1": PlayerState(seat="p1", name="P1", in_game=True, life=40, stats={}),
        "p2": PlayerState(seat="p2", name="P2", in_game=True, life=40, stats={}),
    }
    if libraries:
        for seat, oids in libraries.items():
            if seat in players:
                zones = getattr(players[seat], "zones", None)
                if isinstance(zones, dict):
                    zones["library"] = list(oids)
                else:
                    players[seat].zones = {"library": list(oids)}
    state_kwargs: dict[str, Any] = {
        "cards": {card.object_id: card for card in cards},
        "players": players,
        "events": [],
        "turn_order": ("p1", "p2"),
        "turn_number": turn_sequence,
        "turn_sequence": turn_sequence,
        "active_seat": active_seat,
    }
    if include_annotations:
        state_kwargs["annotations"] = []
    state = SimpleNamespace(**state_kwargs)

    def move_card(object_id: str, dest: str, *, controller: str | None = None, reason: str = "") -> None:
        card = state.cards[object_id]
        card.zone = dest
        if controller is not None:
            card.controller = controller

    def emit_event(kind: str, payload: dict[str, Any]) -> None:
        state.events.append({"kind": kind, "payload": payload})

    return SimpleNamespace(
        state=state,
        actor=active_seat,
        move_card=move_card,
        emit_event=emit_event,
    )


def make_namespace_card(
    object_id: str,
    *,
    ref: str | None = None,
    name: str,
    type_line: str,
    zone: str = "battlefield",
    owner: str | None = None,
    controller: str = "p1",
    mana_value: int | None = None,
    mana_cost: str | None = None,
    logical_object_id: str | None = None,
    zone_timestamp: int | None = None,
    is_token: bool | None = None,
    phased_out: bool | None = None,
    face_down: bool | None = None,
    include_annotations: bool = False,
) -> SimpleNamespace:
    kwargs: dict[str, Any] = {
        "object_id": object_id,
        "ref": ref if ref is not None else f"ref:{object_id}",
        "name": name,
        "type_line": type_line,
        "zone": zone,
        "controller": controller,
    }
    if owner is not None:
        kwargs["owner"] = owner
    if mana_value is not None:
        kwargs["mana_value"] = mana_value
    if mana_cost is not None:
        kwargs["mana_cost"] = mana_cost
    if logical_object_id is not None:
        kwargs["logical_object_id"] = logical_object_id
    if zone_timestamp is not None:
        kwargs["zone_timestamp"] = zone_timestamp
    if is_token is not None:
        kwargs["is_token"] = is_token
    if phased_out is not None:
        kwargs["phased_out"] = phased_out
    if face_down is not None:
        kwargs["face_down"] = face_down
    if include_annotations:
        kwargs["annotations"] = {}
    return SimpleNamespace(**kwargs)


def setup_inline_card_suite_cls(
    cls: type[Any],
    *,
    fixture_name: str,
    db_name: str,
    deck_name: str,
    cards: Sequence[dict[str, Any]],
    deck_entries: Sequence[Any] | None = None,
    commanders: Sequence[str] | None = None,
) -> None:
    import json
    from pathlib import Path
    import tempfile

    from quorune.carddb import CardDatabase
    from quorune.deck import DeckDefinition, DeckEntry
    from quorune.rules.capabilities import load_default_capability_registry
    from scripts.build_test_database import build_fixture_database

    cls._tmpdir = tempfile.TemporaryDirectory()
    root = Path(cls._tmpdir.name)
    fixture_path = root / fixture_name
    fixture_path.write_text(
        json.dumps({"schema_version": 1, "cards": list(cards)}),
        encoding="utf-8",
    )
    db_path = root / db_name
    build_fixture_database([fixture_path], db_path)
    cls.db = CardDatabase(db_path)
    cls.registry = load_default_capability_registry()
    entries = list(deck_entries) if deck_entries is not None else [
        DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
        DeckEntry("Plains", 99),
    ]
    commander_names = list(commanders) if commanders is not None else ["Isamaru, Hound of Konda"]
    cls.deck = DeckDefinition(deck_name, entries, commander_names)


def make_card_suite_game(
    db: CardDatabase,
    deck: Any,
    registry: Any,
    seed: int,
    *records: CardRecord,
    players: int = 4,
) -> Any:
    from common import keep_all, make_session
    from quorune.oracle_ir import register_generated_programs

    session = make_session(db, deck, deck, seed=seed, players=players)
    keep_all(session)
    register_generated_programs(
        db,
        session.engine.semantics,
        list(records),
        trust_level="trusted",
        capability_registry=registry,
        capability_profile="commander_review",
    )
    engine = session.engine
    engine.state.phase = "precombat_main"
    engine.state.step = "main"
    engine.state.active_player = "A"
    engine.permissions.invalidate_current()
    engine._grant_priority("A")
    return session


def put_named_card(
    session: Any,
    oid_prefix: str,
    record: CardRecord,
    *,
    owner: str,
    zone: str,
    ref: str,
    tapped: bool = False,
) -> CardInstance:
    engine = session.engine
    oid = f"{oid_prefix}-{ref}"
    card = CardInstance(
        object_id=oid,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=owner,
        controller=owner,
        zone=zone,
        ref=ref,
        tapped=tapped,
    )
    engine.state.cards[oid] = card
    engine.state.players[owner].zones[zone].append(oid)
    if zone == "battlefield":
        engine._reset_zone_change(card, "battlefield")
    return card


def assert_matches_pinned_if_available(
    test_case: Any,
    local_record: CardRecord,
    *,
    fields: Sequence[str] = ("oracle_id", "mana_cost", "type_line"),
) -> None:
    import os
    from pathlib import Path

    pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
    if not pinned or not Path(pinned).exists():
        return
    from quorune.carddb import CardDatabase

    with CardDatabase(Path(pinned)) as real_db:
        real = real_db.lookup(local_record.name, fuzzy=False)
        for field in fields:
            test_case.assertEqual(getattr(real, field), getattr(local_record, field))


def drain_stack_until_choice(session: Any, *, max_steps: int = 40) -> None:
    from common import pass_current

    engine = session.engine
    for _ in range(max_steps):
        if not engine.state.stack:
            return
        decision = engine.state.pending_decision
        if decision is not None and decision.kind != "priority":
            return
        if not session.pending_principals():
            engine._issue_priority(engine.state.priority_player or engine.state.active_player)
        pass_current(session)


def bind_witness_methods(witness_cls: type[Any], *names: str) -> Any:
    """Copy named descriptors from ``witness_cls`` without shadowing class overrides."""
    def _decorate(cls: type[Any]) -> type[Any]:
        for name in names:
            if name not in cls.__dict__:
                setattr(cls, name, getattr(witness_cls, name))
        return cls

    return _decorate
