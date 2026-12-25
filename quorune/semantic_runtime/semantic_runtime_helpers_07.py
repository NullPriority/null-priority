"""Shared zone-move dispatch helpers for semantic_runtime.

Consolidates repeated ``sink.move_card`` / ``ZoneTransitionOwner`` dispatch
and lightweight ``state.players[*].zones`` fallback mutations.
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Literal

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090

DispatchOrder = Literal["sink_only", "zto_only", "sink_then_zto", "zto_then_sink"]
ZtoGuard = Literal["always", "sink_move_card", "active_seats", "sink_move_and_active_seats", "isinstance"]
ControllerKwargMode = Literal["always", "battlefield_only", "omit", "if_not_none"]
RemoveMode = Literal[
    "old_ctrl_and_owner",
    "old_ctrl_else_scan",
    "old_ctrl_else_owner",
    "owner_only",
    "old_zone_all_players",
    "all_players_all_zones",
]


def _remove_ident_from_list(zone_list: Any, oid: str, ref: str | None = None) -> bool:
    if not isinstance(zone_list, list):
        return False
    removed = False
    if oid and oid in zone_list:
        zone_list.remove(oid)
        removed = True
    if ref and ref in zone_list:
        zone_list.remove(ref)
        removed = True
    return removed


def _remove_from_players_zones(
    players: dict[str, Any],
    oid: str,
    *,
    old_zone: str,
    old_controller: str | None,
    owner: str | None,
    ref: str | None = None,
    remove_mode: RemoveMode = "old_ctrl_else_scan",
) -> None:
    if not players or not oid:
        return

    if remove_mode == "all_players_all_zones":
        for pstate in players.values():
            zones = getattr(pstate, "zones", None)
            if not isinstance(zones, dict):
                continue
            for zlist in zones.values():
                _remove_ident_from_list(zlist, oid, ref)
        return

    if not old_zone:
        return

    if remove_mode == "old_zone_all_players":
        for pstate in players.values():
            zones = getattr(pstate, "zones", None)
            if isinstance(zones, dict):
                _remove_ident_from_list(zones.get(old_zone), oid, ref)
        return

    if remove_mode == "owner_only":
        if owner and owner in players:
            zones = getattr(players[owner], "zones", None)
            if isinstance(zones, dict):
                _remove_ident_from_list(zones.get(old_zone), oid, ref)
        return

    if remove_mode == "old_ctrl_and_owner":
        seen: set[str] = set()
        for seat in (old_controller, owner):
            if not seat or seat in seen:
                continue
            seen.add(seat)
            pstate = players.get(seat)
            if pstate is None:
                continue
            zones = getattr(pstate, "zones", None)
            if isinstance(zones, dict):
                _remove_ident_from_list(zones.get(old_zone), oid, ref)
        return

    if remove_mode == "old_ctrl_else_owner":
        if old_controller and old_controller in players:
            zones = getattr(players[old_controller], "zones", None)
            if isinstance(zones, dict):
                _remove_ident_from_list(zones.get(old_zone), oid, ref)
        elif owner and owner in players:
            zones = getattr(players[owner], "zones", None)
            if isinstance(zones, dict):
                _remove_ident_from_list(zones.get(old_zone), oid, ref)
        return

    # Default: old_ctrl_else_scan
    if old_controller and old_controller in players:
        zones = getattr(players[old_controller], "zones", None)
        if isinstance(zones, dict):
            _remove_ident_from_list(zones.get(old_zone), oid, ref)
        return
    for pstate in players.values():
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, dict) and _remove_ident_from_list(zones.get(old_zone), oid, ref):
            break


def _append_to_player_zone(
    players: dict[str, Any],
    seat: str | None,
    zone: str,
    oid: str,
    *,
    dedup: bool = True,
) -> None:
    if not seat or not oid:
        return
    pstate = players.get(seat)
    if pstate is None:
        return
    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        return
    zlist = zones.get(zone)
    if not isinstance(zlist, list):
        zlist = []
        zones[zone] = zlist
    if dedup:
        if oid not in zlist:
            zlist.append(oid)
    else:
        zlist.append(oid)


def _zto_guard_passes(sink: Any, guard: ZtoGuard) -> bool:
    if guard == "always":
        return True
    if guard == "sink_move_card":
        return callable(getattr(sink, "move_card", None))
    if guard == "active_seats":
        return callable(getattr(sink, "active_seats", None))
    if guard == "sink_move_and_active_seats":
        return callable(getattr(sink, "move_card", None)) and callable(
            getattr(sink, "active_seats", None)
        )
    if guard == "isinstance":
        return True
    return False


def _build_move_kwargs(
    destination: str,
    *,
    controller: str | None,
    controller_mode: ControllerKwargMode,
    exiling_controller: str | None,
    include_exiling: bool,
    reason: str | None,
    tapped: bool | None,
) -> dict[str, Any]:
    kwargs: dict[str, Any] = {}
    if controller_mode == "always" and controller is not None:
        kwargs["controller"] = controller
    elif controller_mode == "battlefield_only" and destination == "battlefield" and controller is not None:
        kwargs["controller"] = controller
    elif controller_mode == "if_not_none" and controller is not None:
        kwargs["controller"] = controller
    if include_exiling and destination == "exile" and exiling_controller is not None:
        kwargs["exiling_controller"] = exiling_controller
    if reason is not None:
        kwargs["reason"] = reason
    if tapped is not None:
        kwargs["tapped"] = tapped
    return kwargs


def _try_zto_move(
    sink: Any,
    oid: str,
    destination: str,
    *,
    guard: ZtoGuard,
    controller: str | None,
    controller_mode: ControllerKwargMode,
    exiling_controller: str | None,
    include_exiling: bool,
    reason: str | None,
    tapped: bool | None,
    catch_errors: bool,
) -> bool:
    if not _zto_guard_passes(sink, guard):
        return False
    try:
        from ..zone_transitions import ZoneTransitionOwner

        if guard == "isinstance":
            if not isinstance(sink, ZoneTransitionOwner):
                return False
            zto = sink
        else:
            zto = ZoneTransitionOwner(sink)
        kwargs = _build_move_kwargs(
            destination,
            controller=controller,
            controller_mode=controller_mode,
            exiling_controller=exiling_controller,
            include_exiling=include_exiling,
            reason=reason,
            tapped=tapped,
        )
        zto.move_card(oid, destination, **kwargs)
        return True
    except Exception:
        if catch_errors:
            return False
        raise


def _try_sink_move(
    sink: Any,
    oid: str,
    destination: str,
    *,
    controller: str | None,
    controller_mode: ControllerKwargMode,
    exiling_controller: str | None,
    include_exiling: bool,
    reason: str | None,
    tapped: bool | None,
    catch_errors: bool,
    catch_type_error_only: bool,
) -> bool:
    move_fn = getattr(sink, "move_card", None)
    if not callable(move_fn):
        return False
    kwargs = _build_move_kwargs(
        destination,
        controller=controller,
        controller_mode=controller_mode,
        exiling_controller=exiling_controller,
        include_exiling=include_exiling,
        reason=reason,
        tapped=tapped,
    )
    try:
        move_fn(oid, destination, **kwargs)
        return True
    except TypeError:
        if catch_type_error_only or catch_errors:
            return False
        raise
    except Exception:
        if catch_errors:
            return False
        raise


def _dispatch_zone_move(
    sink: Any,
    oid: str,
    destination: str,
    *,
    dispatch_order: DispatchOrder,
    zto_guard: ZtoGuard,
    zto_ctrl: str | None,
    sink_ctrl: str | None,
    zto_controller_mode: ControllerKwargMode,
    sink_controller_mode: ControllerKwargMode,
    exiling_controller: str | None,
    zto_include_exiling: bool,
    sink_include_exiling: bool,
    reason: str | None,
    sink_include_reason: bool,
    tapped: bool | None,
    sink_include_tapped: bool,
    zto_include_tapped: bool,
    catch_dispatch: bool,
    catch_type_error_only: bool,
) -> bool:
    def _do_sink() -> bool:
        return _try_sink_move(
            sink,
            oid,
            destination,
            controller=sink_ctrl,
            controller_mode=sink_controller_mode,
            exiling_controller=exiling_controller,
            include_exiling=sink_include_exiling,
            reason=reason if sink_include_reason else None,
            tapped=tapped if sink_include_tapped else None,
            catch_errors=catch_dispatch,
            catch_type_error_only=catch_type_error_only,
        )

    def _do_zto() -> bool:
        return _try_zto_move(
            sink,
            oid,
            destination,
            guard=zto_guard,
            controller=zto_ctrl,
            controller_mode=zto_controller_mode,
            exiling_controller=exiling_controller,
            include_exiling=zto_include_exiling,
            reason=None,
            tapped=tapped if zto_include_tapped else None,
            catch_errors=catch_dispatch,
        )

    if dispatch_order == "sink_only":
        return _do_sink()
    if dispatch_order == "zto_only":
        return _do_zto()
    if dispatch_order == "sink_then_zto":
        return _do_sink() or _do_zto()
    if dispatch_order == "zto_then_sink":
        return _do_zto() or _do_sink()
    return False


def shared_move_card_zone_dispatch(
    sink: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str | None = None,
    controller: str | None = None,
    exiling_controller: str | None = None,
    reason: str | None = None,
    tapped: bool | None = None,
    dispatch_order: DispatchOrder = "zto_only",
    zto_guard: ZtoGuard = "always",
    zto_controller_mode: ControllerKwargMode = "always",
    sink_controller_mode: ControllerKwargMode = "always",
    zto_include_exiling: bool = True,
    sink_include_exiling: bool = False,
    sink_include_reason: bool = False,
    sink_include_tapped: bool = False,
    zto_include_tapped: bool = False,
    catch_dispatch: bool = True,
    catch_type_error_only: bool = False,
    remove_mode: RemoveMode = "old_ctrl_else_scan",
    include_ref_on_remove: bool = False,
    remove_from_all_fn: Callable[..., None] | None = None,
    dedup_append: bool = True,
    set_controller: bool = True,
    only_set_controller_on_battlefield: bool = False,
    reset_tapped: bool = False,
    set_tapped_value: bool | None = None,
    require_oid: bool = False,
    check_old_zone_diff: bool = False,
    verify_zone_on_return: bool = False,
    return_bool: bool = False,
    fallback_owner_attr: bool = True,
) -> bool | None:
    """Move ``card`` to ``destination`` via ``sink.move_card`` / ``ZoneTransitionOwner`` with state fallback."""
    if card is None:
        return False if return_bool else None
    oid = str(getattr(card, "object_id", "") or "")
    if require_oid and not oid:
        return False if return_bool else None

    old_zone = str(getattr(card, "zone", "") or "")
    raw_owner = getattr(card, "owner", None)
    raw_ctrl = getattr(card, "controller", None)
    resolved_owner = str(owner_seat or raw_owner or raw_ctrl or controller or exiling_controller or "")
    old_controller = str(raw_ctrl or resolved_owner or "")
    dest_seat = str(controller if controller is not None else resolved_owner)
    ctrl_fallback = controller if controller is not None else (resolved_owner if fallback_owner_attr else None)

    dispatched = _dispatch_zone_move(
        sink,
        oid,
        destination,
        dispatch_order=dispatch_order,
        zto_guard=zto_guard,
        zto_ctrl=ctrl_fallback,
        sink_ctrl=ctrl_fallback,
        zto_controller_mode=zto_controller_mode,
        sink_controller_mode=sink_controller_mode,
        exiling_controller=exiling_controller,
        zto_include_exiling=zto_include_exiling,
        sink_include_exiling=sink_include_exiling,
        reason=reason,
        sink_include_reason=sink_include_reason,
        tapped=tapped,
        sink_include_tapped=sink_include_tapped,
        zto_include_tapped=zto_include_tapped,
        catch_dispatch=catch_dispatch,
        catch_type_error_only=catch_type_error_only,
    )

    if dispatched:
        if return_bool:
            if verify_zone_on_return:
                return str(getattr(card, "zone", "") or "").lower() == destination.lower()
            return True
        return None

    if check_old_zone_diff and old_zone.lower() == destination.lower():
        return False if return_bool else None

    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    if remove_from_all_fn is not None:
        remove_from_all_fn(state, oid)
    else:
        ref = str(getattr(card, "ref", "") or "") if include_ref_on_remove else None
        _remove_from_players_zones(
            players,
            oid,
            old_zone=old_zone,
            old_controller=old_controller,
            owner=resolved_owner,
            ref=ref or None,
            remove_mode=remove_mode,
        )

    _append_to_player_zone(players, dest_seat, destination, oid, dedup=dedup_append)
    card.zone = destination
    if set_controller and dest_seat:
        if not only_set_controller_on_battlefield or destination == "battlefield":
            card.controller = dest_seat
    if set_tapped_value is not None:
        card.tapped = set_tapped_value
    elif reset_tapped:
        card.tapped = False
    return True if return_bool else None


def shared_move_card_by_oid_sink_or_engine(
    sink: Any,
    object_id: str,
    dest: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
    reason: str = "",
    use_zto_for_exile: bool = False,
    check_old_zone_diff: bool = False,
    set_controller_if_none: bool = False,
) -> bool:
    """Move card identified by ``object_id`` via ``sink.move_card``, ``sink.engine.move_card``, or direct attr update."""
    state = shared_resolve_state_87928090(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    dest_lower = dest.lower()

    if use_zto_for_exile and dest_lower == "exile" and exiling_controller is not None:
        owner = getattr(sink, "zone_transition_owner", None)
        if owner is None:
            try:
                from ..zone_transitions import ZoneTransitionOwner

                engine = getattr(sink, "engine", None)
                if engine is not None and hasattr(ZoneTransitionOwner, "move_card"):
                    try:
                        owner = ZoneTransitionOwner(engine)
                    except Exception:
                        owner = None
            except Exception:
                owner = None
        if owner is not None and callable(getattr(owner, "move_card", None)):
            try:
                owner.move_card(object_id, dest, exiling_controller=exiling_controller)
                return str(getattr(card, "zone", "") or "").lower() == dest_lower
            except Exception:
                pass

    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            if controller is not None:
                move_fn(object_id, dest, controller=controller, reason=reason)
            else:
                move_fn(object_id, dest, reason=reason)
            return str(getattr(card, "zone", "") or "").lower() == dest_lower
        except TypeError:
            try:
                if controller is not None:
                    move_fn(object_id, dest, controller=controller)
                else:
                    move_fn(object_id, dest)
                return str(getattr(card, "zone", "") or "").lower() == dest_lower
            except Exception:
                pass

    engine = getattr(sink, "engine", None)
    if engine is not None:
        eng_move = getattr(engine, "move_card", None)
        if callable(eng_move):
            try:
                if controller is not None or set_controller_if_none:
                    eng_move(object_id, dest, controller=controller)
                else:
                    eng_move(object_id, dest)
                return str(getattr(card, "zone", "") or "").lower() == dest_lower
            except Exception:
                pass

    if check_old_zone_diff and prev_zone == dest_lower:
        return False
    setattr(card, "zone", dest_lower)
    if controller is not None:
        setattr(card, "controller", controller)
    return True


def shared_move_card_to_owner_zone_simple(
    sink: Any,
    card: Any,
    zone: str,
    *,
    owner_fallback: str = "",
    exiling_controller: str | None = None,
    dispatch_order: DispatchOrder = "zto_only",
    zto_guard: ZtoGuard = "sink_move_card",
    remove_mode: RemoveMode = "old_ctrl_else_scan",
    reset_tapped: bool = False,
    return_bool: bool = False,
    require_oid: bool = False,
    catch_dispatch: bool = True,
) -> bool | None:
    """Move ``card`` to its owner's ``zone`` (graveyard, hand, or exile) with lightweight fallback."""
    owner_seat = str(getattr(card, "owner", None) or owner_fallback or "") if card is not None else ""
    return shared_move_card_zone_dispatch(
        sink,
        card,
        zone,
        owner_seat=owner_seat,
        controller=owner_seat,
        exiling_controller=exiling_controller,
        dispatch_order=dispatch_order,
        zto_guard=zto_guard,
        zto_controller_mode="always",
        sink_controller_mode="always",
        zto_include_exiling=(zone == "exile" and exiling_controller is not None),
        catch_dispatch=catch_dispatch,
        remove_mode=remove_mode,
        reset_tapped=reset_tapped,
        return_bool=return_bool,
        require_oid=require_oid,
    )


def _try_oid_move_call(
    move_fn: Any,
    object_id: str,
    dest: str,
    *,
    controller: str | None = None,
    tapped: bool | None = None,
    reason: str | None = None,
    catch_all: bool = False,
) -> bool:
    """Invoke a ``move_card`` callable with optional kwargs and TypeError fallback."""
    if not callable(move_fn):
        return False
    kwargs: dict[str, Any] = {}
    if controller is not None:
        kwargs["controller"] = controller
    if tapped is not None:
        kwargs["tapped"] = tapped
    if reason is not None:
        kwargs["reason"] = reason
    try:
        move_fn(object_id, dest, **kwargs)
        return True
    except TypeError:
        try:
            fallback_kwargs: dict[str, Any] = {}
            if controller is not None:
                fallback_kwargs["controller"] = controller
            move_fn(object_id, dest, **fallback_kwargs)
            return True
        except Exception:
            return False
    except Exception:
        if catch_all:
            return False
        raise


def _update_zone_container(
    container: Any,
    object_id: str,
    *,
    remove: bool,
) -> None:
    if remove:
        if isinstance(container, list) and object_id in container:
            container.remove(object_id)
        elif isinstance(container, set):
            container.discard(object_id)
    else:
        if isinstance(container, list) and object_id not in container:
            container.append(object_id)
        elif isinstance(container, set):
            container.add(object_id)


def shared_move_card_by_oid_with_zones(
    sink: Any,
    object_id: str,
    dest: str,
    *,
    controller: str | None = None,
    tapped: bool | None = None,
    reason: str | None = None,
    engine_first: bool = False,
    try_zto_first: bool = False,
    check_old_zone_diff: bool = False,
    catch_all: bool = True,
    fallback_owner_only: bool = True,
    fallback_dest_by_zone: bool = False,
    fallback_update_zones: bool = True,
    fallback_keep_prev_ctrl: bool = False,
    pass_controller_none_to_engine: bool = False,
) -> bool:
    """Move card identified by ``object_id`` via sink/engine/ZTO with zone-container fallback."""
    state = shared_resolve_state_87928090(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    dest_l = dest.lower()

    if check_old_zone_diff and prev_zone == dest_l and try_zto_first:
        return False

    if try_zto_first and hasattr(sink, "state") and hasattr(sink, "card_db"):
        try:
            from ..zone_transitions import ZoneTransitionOwner

            zto = ZoneTransitionOwner(sink)
            zto.move_card(object_id, dest, controller=controller)
            return str(getattr(card, "zone", "") or "").lower() == dest_l
        except Exception:
            pass

    engine = getattr(sink, "engine", None)
    if engine_first:
        move_fn = (
            getattr(engine, "move_card", None)
            if engine is not None
            else getattr(sink, "move_card", None)
        )
        if _try_oid_move_call(move_fn, object_id, dest_l, controller=controller, tapped=tapped, reason=reason, catch_all=catch_all):
            return str(getattr(card, "zone", "") or "").lower() == dest_l
    else:
        if _try_oid_move_call(getattr(sink, "move_card", None), object_id, dest, controller=controller, tapped=tapped, reason=reason, catch_all=catch_all):
            return str(getattr(card, "zone", "") or "").lower() == dest_l
        if engine is not None:
            eng_move = getattr(engine, "move_card", None)
            if callable(eng_move):
                try:
                    if pass_controller_none_to_engine or controller is not None:
                        eng_kwargs: dict[str, Any] = {"controller": controller}
                    else:
                        eng_kwargs = {}
                    if tapped is not None:
                        eng_kwargs["tapped"] = tapped
                    eng_move(object_id, dest, **eng_kwargs)
                    return str(getattr(card, "zone", "") or "").lower() == dest_l
                except Exception:
                    pass

    if check_old_zone_diff and prev_zone == dest_l:
        return False

    if fallback_update_zones:
        players = getattr(state, "players", None) or {}
        owner_seat = str(getattr(card, "owner", None) or getattr(card, "controller", None) or "")
        prev_ctrl = str(getattr(card, "controller", None) or owner_seat or "")
        remove_seats = (owner_seat,) if fallback_owner_only else tuple(dict.fromkeys((prev_ctrl, owner_seat)))
        for seat in remove_seats:
            pstate = players.get(seat)
            zones = getattr(pstate, "zones", None) if pstate is not None else None
            if isinstance(zones, dict) or hasattr(zones, "get"):
                _update_zone_container(zones.get(prev_zone), object_id, remove=True)
        if fallback_owner_only:
            target_seat = owner_seat
        elif fallback_dest_by_zone and dest_l not in {"graveyard", "hand", "library", "exile"}:
            target_seat = controller if controller is not None else prev_ctrl
        else:
            target_seat = owner_seat
        t_pstate = players.get(target_seat)
        t_zones = getattr(t_pstate, "zones", None) if t_pstate is not None else None
        if isinstance(t_zones, dict) or hasattr(t_zones, "get"):
            _update_zone_container(t_zones.get(dest_l), object_id, remove=False)

    setattr(card, "zone", dest_l)
    if controller is not None:
        setattr(card, "controller", controller)
    elif fallback_keep_prev_ctrl:
        prev_ctrl = str(getattr(card, "controller", None) or getattr(card, "owner", None) or "")
        setattr(card, "controller", prev_ctrl)
    if tapped is not None:
        setattr(card, "tapped", bool(tapped))
    return True


def shared_apply_card_zone_fallback(
    sink: Any,
    card: Any,
    destination: str,
    *,
    owner_seat: str = "",
    dest_controller: str = "",
    remove_mode: RemoveMode = "old_ctrl_else_scan",
    include_ref_on_remove: bool = False,
    dest_zone_owner_outside_bf: bool = True,
    set_controller_mode: Literal[
        "always", "bf_else_owner", "if_dest_controller", "bf_or_public"
    ] = "bf_else_owner",
    tapped: bool | None = None,
    require_tapped_attr: bool = False,
    reset_battlefield_damage: bool = False,
    turn_sequence: int | None = None,
    require_dest_zone_exists: bool = False,
) -> None:
    """Apply lightweight ``state.players[*].zones`` fallback for a zone move."""
    state = shared_resolve_state_87928090(sink)
    players = getattr(state, "players", None) or {}
    oid = str(getattr(card, "object_id", "") or "")
    old_zone = str(getattr(card, "zone", "") or "")
    old_ctrl = str(getattr(card, "controller", "") or owner_seat or "")
    resolved_owner = owner_seat or str(getattr(card, "owner", "") or dest_controller or "")
    ref = str(getattr(card, "ref", "") or "") if include_ref_on_remove else None
    _remove_from_players_zones(
        players,
        oid,
        old_zone=old_zone,
        old_controller=old_ctrl,
        owner=resolved_owner,
        ref=ref or None,
        remove_mode=remove_mode,
    )
    if destination == "battlefield":
        dest_seat = dest_controller or resolved_owner
    elif dest_zone_owner_outside_bf:
        dest_seat = resolved_owner or dest_controller
    else:
        dest_seat = dest_controller or resolved_owner
    if dest_seat and dest_seat in players:
        zones = getattr(players[dest_seat], "zones", None)
        if isinstance(zones, dict) and (not require_dest_zone_exists or destination in zones):
            _append_to_player_zone(players, dest_seat, destination, oid, dedup=True)
    card.zone = destination
    if set_controller_mode == "always" and dest_seat:
        card.controller = dest_seat
    elif set_controller_mode == "bf_else_owner":
        card.controller = (dest_controller or resolved_owner) if destination == "battlefield" else resolved_owner
    elif set_controller_mode == "if_dest_controller" and dest_controller:
        card.controller = dest_controller
    elif set_controller_mode == "bf_or_public":
        if destination == "battlefield" and dest_seat:
            card.controller = dest_seat
        elif destination in ("graveyard", "hand", "exile") and resolved_owner:
            card.controller = resolved_owner
    if tapped is not None and (not require_tapped_attr or hasattr(card, "tapped")):
        card.tapped = tapped
    if destination == "battlefield":
        if reset_battlefield_damage and hasattr(card, "marked_damage"):
            card.marked_damage = 0
        if turn_sequence is not None and hasattr(card, "entered_battlefield_turn_sequence"):
            card.entered_battlefield_turn_sequence = turn_sequence


def shared_move_card_to_graveyard_combat_reset(
    state: Any,
    card: Any,
    *,
    owner: str,
    card_ref: str,
    remove_from_all_fn: Callable[[Any, Any], None],
    require_ref: bool = True,
) -> None:
    """Move ``card`` to ``owner``'s graveyard and clear attacking combat flags."""
    remove_from_all_fn(state, card)
    card.zone = "graveyard"
    card.controller = owner
    if hasattr(card, "attacking"):
        card.attacking = False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        ann.pop("attacking", None)
        ann.pop("in_combat_attacking", None)
    pstate = (getattr(state, "players", None) or {}).get(owner)
    if pstate is not None:
        gy = getattr(pstate, "graveyard", None)
        if isinstance(gy, list) and (not require_ref or card_ref) and card_ref not in gy:
            gy.append(card_ref)


def shared_move_card_state_only(
    state: Any,
    card: Any,
    zone_name: str,
    *,
    seat: str = "",
    token: str = "",
    remove_from_all_fn: Callable[[Any, str], None] | None = None,
    set_controller: bool = False,
    require_zone_attr: bool = False,
    reset_tapped: bool = False,
    require_tapped_attr: bool = False,
    reset_marked_damage: bool = False,
    require_damage_attr: bool = False,
    append_player_zones: bool = False,
    append_player_attr: bool = False,
    append_global_attr: bool = False,
    setdefault_player_zone: bool = False,
    dedup: bool = True,
    require_token: bool = True,
) -> None:
    """Move ``card`` in lightweight state containers without engine dispatch."""
    if remove_from_all_fn is not None and state is not None and token:
        remove_from_all_fn(state, token)
    if not require_zone_attr or hasattr(card, "zone"):
        card.zone = zone_name
    if set_controller and (not require_zone_attr or (seat and hasattr(card, "controller"))):
        card.controller = seat
    if reset_tapped and (not require_tapped_attr or hasattr(card, "tapped")):
        card.tapped = False
    if reset_marked_damage and (not require_damage_attr or hasattr(card, "marked_damage")):
        card.marked_damage = 0

    def _append(container: Any) -> None:
        if isinstance(container, list) and (not require_token or token) and (not dedup or token not in container):
            container.append(token)

    pstate = (getattr(state, "players", None) or {}).get(seat) if seat else None
    if pstate is not None:
        if append_player_zones:
            zones = getattr(pstate, "zones", None)
            if isinstance(zones, dict) or hasattr(zones, "get"):
                zlist = (
                    zones.setdefault(zone_name, [])
                    if (setdefault_player_zone and isinstance(zones, dict))
                    else zones.get(zone_name)
                )
                _append(zlist)
        if append_player_attr:
            _append(getattr(pstate, zone_name, None))
    if append_global_attr:
        _append(getattr(state, zone_name, None))


def shared_move_card_to_library_bottom(
    sink: Any,
    card: Any,
    owner: str,
    *,
    object_id: str | None = None,
    use_zto: bool = True,
    reason: str | None = None,
    remove_mode: Literal["old_ctrl_else_scan", "hand_all_players", "owner_all_zones"] = "old_ctrl_else_scan",
    allow_tuple_library: bool = False,
    set_controller: bool = True,
    reset_tapped: bool = True,
) -> None:
    """Move ``card`` (or ``object_id``) to the bottom (index 0) of ``owner``'s library."""
    oid = str(object_id if object_id is not None else getattr(card, "object_id", ""))
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        kwargs: dict[str, Any] = {"controller": owner, "position": "bottom"}
        if reason is not None:
            kwargs["reason"] = reason
        if use_zto:
            from ..zone_transitions import ZoneTransitionOwner

            ZoneTransitionOwner(sink).move_card(oid, "library", **kwargs)
        else:
            move_fn(oid, "library", **kwargs)
        return

    state = shared_resolve_state_87928090(sink)
    if card is None:
        card = (getattr(state, "cards", None) or {}).get(oid)
        if card is None:
            return
    players = getattr(state, "players", {}) or {}
    if remove_mode == "owner_all_zones":
        player = players[owner]
        for zlist in player.zones.values():
            if isinstance(zlist, list) and oid in zlist:
                zlist.remove(oid)
        lib = player.zones["library"]
        if isinstance(lib, list):
            lib.insert(0, oid)
        elif allow_tuple_library:
            player.zones["library"] = (oid, *tuple(lib))
    else:
        if remove_mode == "hand_all_players":
            for pstate in players.values():
                hand = pstate.zones.get("hand", [])
                if oid in hand:
                    hand.remove(oid)
        else:
            old_zone = str(getattr(card, "zone", "") or "")
            old_controller = str(getattr(card, "controller", None) or owner)
            _remove_from_players_zones(
                players,
                oid,
                old_zone=old_zone,
                old_controller=old_controller,
                owner=owner,
                remove_mode="old_ctrl_else_scan",
            )
        dest_player = players.get(owner)
        if dest_player is not None:
            dest_zone = dest_player.zones.setdefault("library", [])
            if oid in dest_zone:
                dest_zone.remove(oid)
            dest_zone.insert(0, oid)
    card.zone = "library"
    if set_controller:
        card.controller = owner
    if reset_tapped:
        card.tapped = False


def shared_move_card_to_zone_positioned(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    insert_at_front: bool = False,
    dispatch_sink: bool = True,
    public_zones_to_owner: bool = True,
    remove_mode: Literal["owner_only", "seats_all_occurrences"] = "owner_only",
    set_controller_mode: Literal["bf_if_truthy", "bf_else_owner"] = "bf_if_truthy",
    reset_tapped_outside_bf: bool = False,
) -> None:
    """Move ``card`` to ``destination`` with optional front insertion (index 0) and lightweight fallback."""
    state = shared_resolve_state_87928090(sink)
    oid = str(getattr(card, "object_id", "") or "")
    target_controller = controller or str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")
    if dispatch_sink and not insert_at_front:
        move_fn = getattr(sink, "move_card", None)
        if callable(move_fn):
            try:
                move_fn(oid, destination, controller=target_controller)
                return
            except Exception:
                pass

    old_zone = str(getattr(card, "zone", "") or "")
    owner = str(getattr(card, "owner", "") or target_controller)
    old_ctrl = str(getattr(card, "controller", "") or target_controller)
    players = getattr(state, "players", {}) or {}
    if remove_mode == "seats_all_occurrences":
        if old_zone:
            for pseat in (old_ctrl, owner, target_controller):
                pstate = players.get(pseat)
                if pstate is not None and old_zone in pstate.zones:
                    while oid in pstate.zones[old_zone]:
                        pstate.zones[old_zone].remove(oid)
    else:
        _remove_from_players_zones(
            players,
            oid,
            old_zone=old_zone,
            old_controller=old_ctrl,
            owner=owner,
            remove_mode="owner_only",
        )

    dest_seat = (
        owner
        if public_zones_to_owner and destination in ("library", "hand", "graveyard", "exile")
        else target_controller
    )
    if dest_seat in players:
        dest_list = players[dest_seat].zones.setdefault(destination, [])
        if isinstance(dest_list, list):
            if oid in dest_list:
                dest_list.remove(oid)
            if insert_at_front:
                dest_list.insert(0, oid)
            else:
                dest_list.append(oid)

    card.zone = destination
    if set_controller_mode == "bf_else_owner":
        card.controller = target_controller if destination == "battlefield" else owner
    elif destination == "battlefield" and target_controller:
        card.controller = target_controller
    if reset_tapped_outside_bf and destination != "battlefield":
        card.tapped = False
