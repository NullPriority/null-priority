from __future__ import annotations

import copy
from collections.abc import Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
from typing import Any, Protocol

from .land_play_permissions import current_land_play_options
from ..mana_undo import priority_actions_with_mana_undo
from ..native_rules import native as _native
from ..util import unique_preserving_order
from ..model import CardInstance, GameState
from ..zone_object_state import face_down_exile_viewers
from ..carddb import pinned_catalog_reads
from ..characteristic_read_frames import characteristic_read_frame
from .cross_zone_characteristics import (
    _CROSS_ZONE_HANDLER_IDS,
    _characteristic_eval_handler_ids,
)
from .action_proposals import (
    ActionOffer,
    action_offer_signature_facts,
    freeze_json,
)
from .activation.offer_payload import activation_cost_choice_hints
from .activation.proposal import build_activation_offer
from .activation.query import activation_offer_candidates
from .casting.proposal import build_cast_offer
from .casting.face_queries import offered_cast_methods,candidate_zone_cast_permission
from ..morph import FACE_DOWN_CAST_METHODS
from .morph_actions import build_turn_face_up_offers
from ..suspend import build_suspend_offer
from .staged_cast_lifecycles import staged_cast_offers, staged_candidates
from .room_unlock import build_room_unlock_offers


_STOCK_BUILD_ACTIVATION_OFFER = build_activation_offer
_STOCK_BUILD_ACTIVATION_OFFER_CODE = build_activation_offer.__code__
_STOCK_BUILD_CAST_OFFER = build_cast_offer
_STOCK_BUILD_CAST_OFFER_CODE = build_cast_offer.__code__

_priority_cast_candidate_objects = _native.priority_cast_candidate_objects
_is_unmodified_plain_land_cast_skip = _native.is_unmodified_plain_land_cast_skip
_assemble_priority_action_catalog = _native.assemble_priority_action_catalog
_clone_priority_catalog_value = _native.clone_priority_catalog_value
_native_offer_uses_concealed_source = _native.offer_uses_concealed_source
_filter_concealed_offers = _native.filter_concealed_offers

_PRIORITY_CATALOG_FRAME: ContextVar[tuple[Any, dict[tuple[Any, ...], dict[str, Any]]] | None] = (
    ContextVar("quorune_priority_action_catalog_frame", default=None)
)


@contextmanager
def priority_action_catalog_frame(host: ActionCatalogHost):
    """Reuse read-only cloned priority catalogs within one verified non-mutating frame."""
    existing = _PRIORITY_CATALOG_FRAME.get()
    if existing is not None and existing[0] is host:
        yield existing[1]
        return
    cache: dict[tuple[Any, ...], dict[str, Any]] = {}
    token = _PRIORITY_CATALOG_FRAME.set((host, cache))
    try:
        yield cache
    finally:
        _PRIORITY_CATALOG_FRAME.reset(token)


def _priority_catalog_cache_key(
    host: ActionCatalogHost, seat: str
) -> tuple[Any, ...] | None:
    state = getattr(host, "state", None)
    if type(state) is not GameState or seat not in state.players:
        return None
    concealed = tuple(
        (card.object_id, card.ref) for card in concealed_face_down_exile_cards(state, seat)
    )
    return (
        id(host),
        id(state),
        state.revision,
        state.priority_epoch,
        state.event_sequence,
        state.turn_sequence,
        state.phase_index,
        state.phase,
        state.step,
        state.priority_player,
        tuple(state.priority_passes),
        tuple(host.active_seats),
        seat,
        concealed,
    )


class ActionCatalogHost(Protocol):
    state: Any
    active_seats: list[str]
    semantics: Any

    def _compiled_zone_cast_permission(self, seat: str, card: Any) -> bool: ...

    def _compiled_land_play_permission(
        self, seat: str, card: Any, *, land_face: Mapping[str, Any] | None = None,
    ) -> bool: ...

    def card_record(self, card: Any) -> Any: ...

    def _land_play_faces(self, record: Any) -> list[Mapping[str, Any] | None]: ...

    def _land_entry_life_amount(
        self, record: Any, face: Mapping[str, Any] | None
    ) -> int: ...

    def _activated_abilities(self, card: Any) -> tuple[Any, ...]: ...

    def _crew_threshold(self, ability: Any) -> int | None: ...

    def _crew_candidates(self, seat: str, source: Any) -> list[Any]: ...

def _cast_candidates(host: ActionCatalogHost, seat: str) -> list[Any]:
    return _priority_cast_candidate_objects(host, seat, candidate_zone_cast_permission)


def _cross_zone_type_effects_possible(host: ActionCatalogHost) -> bool:
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return True
    eval_ids = _characteristic_eval_handler_ids(semantics)
    return eval_ids is None or not eval_ids.isdisjoint(_CROSS_ZONE_HANDLER_IDS)


def _cast_offers(
    host: ActionCatalogHost, seat: str
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    castable: list[str] = []
    offers: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    builder = build_cast_offer
    can_skip_plain_lands = (
        builder is _STOCK_BUILD_CAST_OFFER
        and builder.__code__ is _STOCK_BUILD_CAST_OFFER_CODE
        and type(host.state) is GameState
        and seat in host.state.players
        and not _cross_zone_type_effects_possible(host)
    )
    for card in _cast_candidates(host, seat):
        plain_land_check = (
            can_skip_plain_lands
            and type(card) is CardInstance
            and card.zone in ("hand", "command")
            and not card.face_down
            and not card.annotations
        )
        for cast_method, face_name in offered_cast_methods(host, card):
            if plain_land_check and cast_method is None and face_name is None:
                record = host.card_record(card)
                if _is_unmodified_plain_land_cast_skip(card, record, cast_method, face_name, False):
                    continue
            result = builder(
                host,
                seat,
                card,
                cast_method=cast_method,
                face_name=face_name,
            )
            if result.status == "payable":
                assert result.offer is not None
                if card.ref not in castable:
                    castable.append(card.ref)
                offers.append(result.offer.to_dict())
                continue
            if result.reason in {
                "land_not_spell",
                "timing",
                "custom_token",
                "face_down_method_contract_unavailable",
                "morph_contract_unavailable",
            }:
                continue
            diagnostics.append(
                {
                    "id": (
                        f"cast-{cast_method}:{card.ref}"
                        if cast_method in FACE_DOWN_CAST_METHODS
                        else f"cast:{card.ref}"
                    ),
                    "kind": "cast",
                    "card": card.ref,
                    "from": card.zone,
                    "status": result.status,
                    "reason": result.reason,
                }
            )
    return castable, offers, diagnostics


def _land_candidates(
    host: ActionCatalogHost, seat: str, *, permissions: tuple[str, ...] | None = None
) -> list[tuple[Any, Mapping[str, Any] | None]]:
    from .land_play_permissions import land_play_timing_matches, land_play_timing_window
    from ..semantic_runtime.entry_admission import creature_card_entry_is_prohibited

    timing = land_play_timing_window(host.state, seat)
    if permissions is None:
        permissions = current_land_play_options(host, seat)
    if timing is None or not permissions:
        return []
    player = host.state.players[seat]
    result = []
    for object_id in [
        *player.zones["hand"],
        *player.zones["library"][-1:],
        *[
            object_id
            for zone in ("graveyard", "exile")
            for owner in host.active_seats
            for object_id in host.state.players[owner].zones[zone]
        ],
    ]:
        card = host.state.cards[object_id]
        record = host.card_record(card)
        faces = host._land_play_faces(record) if record else []
        if (not faces or not host._compiled_land_play_permission(seat, card)
                or creature_card_entry_is_prohibited(host, card)):
            continue
        result.extend(
            (card, face) for face in faces
            if land_play_timing_matches(timing, card, record, face)
            and (len(faces) == 1 or host._compiled_land_play_permission(seat, card, land_face=face))
        )
    return result


def _land_offers(
    host: ActionCatalogHost, seat: str
) -> tuple[list[str], list[dict[str, Any]]]:
    permission_options = current_land_play_options(host, seat)
    candidates = _land_candidates(host, seat, permissions=permission_options)
    lands = unique_preserving_order([card.ref for card, _face in candidates])
    face_counts = {
        ref: sum(1 for card, _face in candidates if card.ref == ref)
        for ref in lands
    }
    offers = []
    for card, face in candidates:
        record = host.card_record(card)
        face_name = str(face.get("name") or "") if face else ""
        display_name = face_name or (record.name if record else card.printed_name)
        action_id = f"play-land:{card.ref}"
        if face_counts[card.ref] > 1:
            face_index = next(
                index
                for index, candidate in enumerate(record.faces)
                if str(candidate.get("name") or "") == face_name
            )
            action_id += f":face-{face_index}"
        payload: dict[str, Any] = {
            "kind": "play_land",
            "card": card.ref,
            "from": card.zone,
        }
        if permission_options:
            payload["land_play_permission"] = permission_options[0]
        if face_name:
            payload["face"] = face_name
        life_amount = host._land_entry_life_amount(record, face) if record else 0
        from ..semantic_runtime.life_prohibitions import life_payment_prohibited

        if life_amount and not life_payment_prohibited(host, seat):
            payload.setdefault("choice_schema", {})["pay_life"] = {
                "type": "boolean",
                "label": f"Pay {life_amount} life to enter untapped",
                "default": False,
                "life": life_amount,
                "effect": "enters untapped",
            }
        from .source_land_plays import source_land_offer_variants
        offers.extend(source_land_offer_variants(host,seat,card,
            ActionOffer(
                action_id=action_id,
                action="play_land",
                seat=seat,
                label=f"Play {display_name}",
                expiry_revision=host.state.revision,
                payload=freeze_json(payload),
            ).to_dict()
        ))
    return lands, offers


def _ability_hint(
    host: ActionCatalogHost, seat: str, card: Any, ability: Any
) -> dict[str, Any]:
    hint = ability.compact(source_ref=card.ref, zone=card.zone)
    activation_cost_choice_hints(host, seat, card, ability, hint, selected=ability, preview=True)
    fetch_types = ability.library_search_types
    if fetch_types:
        hint["search_types"] = list(fetch_types)
    return hint


def _ability_offers(
    host: ActionCatalogHost, seat: str
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
]:
    strategic: list[dict[str, Any]] = []
    mana: list[dict[str, Any]] = []
    offers: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    builder = build_activation_offer
    keep_catalog = (builder is _STOCK_BUILD_ACTIVATION_OFFER
                    and builder.__code__ is _STOCK_BUILD_ACTIVATION_OFFER_CODE)
    for card, ability, catalog in activation_offer_candidates(host, seat):
        hint = None if keep_catalog else _ability_hint(host, seat, card, ability)
        if keep_catalog:
            result = builder(host, seat, card, ability, _catalog=catalog)
        else:
            result = builder(host, seat, card, ability)
        if result.status != "payable":
            if result.status in {"unpayable", "unresolved"} or result.reason == "mandatory_target_unavailable":
                diagnostics.append({
                    **(hint if hint is not None else _ability_hint(host, seat, card, ability)),
                    "id": f"activate:{card.ref}:{ability.ability_id}",
                    "status": result.status,
                    "reason": result.reason,
                })
            continue
        assert result.offer is not None
        if hint is None:
            hint = _ability_hint(host, seat, card, ability)
        if ability.mana_ability:
            mana.append(hint)
        ordinary_mana = ability.mana_ability and not (
            sum(ability.mana.values())
            or ability.mana_cost_options
            or ability.choices
            or ability.life_payment
            or ability.energy_payment
            or ability.random_discard_payment
            or ability.discard_source
            or ability.sacrifice_source
            or ability.exile_source
            or ability.source_counter_removal_cost is not None
            or ability.uncompiled_costs
        )
        if not ordinary_mana:
            strategic.append(hint)
        offers.append(result.offer.to_dict())
    return strategic, mana, offers, diagnostics


def _concede_offer(host: ActionCatalogHost, seat: str) -> dict[str, Any]:
    return ActionOffer(
        action_id="concede",
        action="concede",
        seat=seat,
        label="Concede game",
        expiry_revision=host.state.revision,
        payload=freeze_json(
            {
                "kind": "concede",
                "choice_schema": {
                    "confirm_concede": {
                        "type": "boolean",
                        "label": "Concede and leave the remaining players in the game",
                        "legal_values": [True],
                        "default": True,
                        "required": True,
                    }
                },
            }
        ),
    ).to_dict()


def _turn_face_up_offers(
    host: ActionCatalogHost,
    seat: str,
) -> tuple[list[str], list[dict[str, Any]]]:
    refs: list[str] = []
    offers: list[dict[str, Any]] = []
    for object_id in host.state.players[seat].zones["battlefield"]:
        card = host.state.cards[object_id]
        if card.controller != seat:
            continue
        current = build_turn_face_up_offers(host, seat, card)
        if not current:
            continue
        refs.append(card.ref)
        offers.extend(offer.to_dict() for offer in current)
    return refs, offers


def _suspend_offers(
    host: ActionCatalogHost,
    seat: str,
) -> tuple[list[str], list[dict[str, Any]]]:
    refs: list[str] = []
    offers: list[dict[str, Any]] = []
    for object_id in host.state.players[seat].zones["hand"]:
        card = host.state.cards[object_id]
        offer = build_suspend_offer(host, seat, card)
        if offer is None:
            continue
        refs.append(card.ref)
        offers.append(offer.to_dict())
    return refs, offers


def _staged_cast_offers(
    host: ActionCatalogHost,
    seat: str,
) -> tuple[list[str], list[dict[str, Any]]]:
    refs: list[str] = []
    offers: list[dict[str, Any]] = []
    for card in staged_candidates(host, seat):
        available = [offer.to_dict() for offer in staged_cast_offers(host, seat, card)]
        if available:
            refs.append(card.ref)
            offers.extend(available)
    return refs, offers


def _room_unlock_offers(host: ActionCatalogHost, seat: str) -> list[dict[str, Any]]:
    from ..shared_type_doors import shared_type_doors_enabled
    if not shared_type_doors_enabled(host.state):
        return []
    return [
        offer.to_dict()
        for object_id in host.state.players[seat].zones["battlefield"]
        for offer in build_room_unlock_offers(host, seat, host.state.cards[object_id])
    ]


def discover_granted_specials(host, seat):
    """Only nominate the actor's hand. GrantedSpecial.current verifies Oracle text."""
    from ..semantic_runtime.action_permissions import GrantedKind, GrantedSpecial, has_instant_speed_self_discard

    for object_id in host.state.players[seat].zones["hand"]:
        card = host.state.cards[object_id]
        if (card.annotations.get("copy_overrides") is None
                and has_instant_speed_self_discard(host.card_record(card))):
            yield GrantedSpecial(
                GrantedKind.DISCARD, seat, object_id, card.logical_object_id,
                card.oracle_id, host.state.turn_sequence,
            )


def _granted_actions(host, seat):
    """Discover through the priority owner only when it can dispatch this action."""
    from ..semantic_runtime.action_permissions import GrantedKind, GrantedSpecial

    discover = getattr(getattr(host, "turn_priority", None), "granted_special_permissions", None)
    if not callable(discover) or host.state.priority_player != seat or seat not in host.active_seats:
        return {}
    grants = tuple(discover(seat))
    if any(type(grant) is not GrantedSpecial for grant in grants):
        return {}
    labels = {
        GrantedKind.STOP: "Stop delayed trigger",
        GrantedKind.IGNORE: "Ignore static effect this turn",
        GrantedKind.DISCARD: "Discard Circling Vultures",
    }
    result = {}
    for grant in grants:
        if not grant.current(host, seat):
            continue
        card = host.state.cards[grant.object_id]
        key = f"granted_special:{grant.kind}:{card.ref}:{grant.authority}"
        if key in result:
            return {}
        offer = ActionOffer(
            action_id=key, action="granted_special", seat=seat,
            label=labels[grant.kind], expiry_revision=host.state.revision,
            payload=freeze_json({
                "grant_id": key, "kind": grant.kind.value, "card": card.ref,
                "source_identity": grant.incarnation,
                **({"before_event": grant.before_event} if grant.before_event is not None else {}),
                "turn": grant.turn, "requirements": grant.requirements,
            }),
        )
        result[key] = (grant, offer)
    return result


def commit_granted_special(host, *, seat, response):
    """Called within a rollback-capable priority transaction."""
    from dataclasses import replace
    from ..errors import GameRuleError
    from ..semantic_runtime.action_permissions import GrantedKind

    host._check_priority(seat)
    key = response.get("grant_id")
    expiry = response.get("expiry_revision")
    if (type(key) is not str or type(expiry) is not int or expiry < 0
            or host.state.revision not in (expiry, expiry + 1)):
        raise GameRuleError("Invalid granted action")
    selected = _granted_actions(host, seat).get(key)
    if selected is None:
        raise GameRuleError("Unavailable granted action")
    grant, offer = selected
    # Session._expand_action_id strips only the ID and action. Reconstruct
    # that payload and reject every client override, even bool-as-int.
    from ..util import stable_json
    expected = replace(offer, expiry_revision=expiry).to_dict()
    del expected["id"], expected["action"]
    if stable_json(dict(response)) != stable_json(expected):
        raise GameRuleError("Stale granted action")
    if grant.kind is GrantedKind.IGNORE:
        host._pay_for_cost(seat, grant.requirements, {"auto_pay": True}, spend_context=None)
        # Payment may move the source. Never bind the exception to a successor.
        source = host.state.cards.get(grant.object_id)
        if source is None or source.logical_object_id != grant.incarnation:
            raise GameRuleError("Static source changed during payment")
        grant.record_payment(host.state)
    elif grant.kind is GrantedKind.STOP:
        grant.target_trigger(host.state).active = False
    else:
        return _discard_special(host, grant, offer, ())
    _finish_granted_special(host, grant, offer)


def _discard_special(host, grant, offer, selections):
    from ..replacement.ordering import ReplacementChoiceRequired, replacement_choice_payload
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    try:
        ZoneTransitionOwner(host).move_card(
            grant.object_id, "graveyard", reason="Circling Vultures special action",
            semantic_events=True, transition_kind=ZoneTransitionKind.DISCARD,
            replacement_selections=selections,
        )
    except ReplacementChoiceRequired as required:
        chooser = required.pending.choice.chooser
        host.permissions.issue(
            kind="replacement.order", role="pilot", actors=[chooser], allowed_actions=["choose"],
            payload_by_actor={chooser: replacement_choice_payload(required.pending, required.effects)},
            continuation={
                "replacement_resume_kind": "special_discard",
                "special_discard": {"seat": grant.actor, "key": offer.action_id,
                                    "identity": grant.incarnation, "turn": grant.turn},
                "replacement_selections": list(selections),
                "replacement_batch": required.batch.to_dict(),
                "replacement_effects": [effect.to_dict() for effect in required.effects],
            },
        )
        return
    _finish_granted_special(host, grant, offer)


def resume_special_discard(host, restored, selection, *, error_type):
    from ..drawing.discard_coordination import same_draw_movement_choice
    from ..replacement.immutable import thaw_value
    from ..replacement.ordering import ReplacementChoiceRequired
    from ..semantic_runtime.action_permissions import GrantedKind, hold_library_tops
    from ..semantic_runtime.zone_replacements import prepare_zone_change_replacement
    from ..zone_trigger_events import ZoneTransitionKind

    sealed = restored.thaw_effect()
    seat = sealed["seat"]
    current = _granted_actions(host, seat).get(sealed["key"])
    if current is None:
        raise error_type("Discard permission expired")
    grant, offer = current
    if (grant.kind is not GrantedKind.DISCARD or grant.incarnation != sealed["identity"]
            or grant.turn != sealed["turn"]):
        raise error_type("Discard source changed")
    selections = tuple(thaw_value(value) for value in restored.replacement_selections)
    with hold_library_tops(host.state):
        try:
            prepare_zone_change_replacement(
                host, host.state.cards[grant.object_id], "graveyard",
                transition_kind=ZoneTransitionKind.DISCARD, selections=selections, error_type=error_type,
            )
        except ReplacementChoiceRequired as required:
            if not same_draw_movement_choice(required, restored):
                raise error_type("Discard replacement changed") from required
        else:
            raise error_type("Discard replacement is no longer pending")
        _discard_special(host, grant, offer, (*selections, selection))


def _finish_granted_special(host, grant, offer):
    from ..mana_undo import clear_mana_undo_stack

    seat = grant.actor
    clear_mana_undo_stack(host.state.players[seat].stats)
    host._log(seat, "granted_special", offer.label, {"kind": grant.kind.value}, importance=2)
    host.turn_priority.complete_special_action(seat)



def _pass_only_actions(host, seat, companion):
    """Prove there are no candidate actions or diagnostic rows to discover."""
    state = host.state
    if type(state) is not GameState or seat not in state.players:
        return None
    zones = state.players[seat].zones
    if companion is not None or any(zones[name] for name in ("hand", "command", "battlefield", "graveyard", "exile")):
        return None
    has_public_candidates = any(
        state.players[owner].zones[name] for owner in host.active_seats
        for name in ("graveyard", "exile", "battlefield")
    )
    if has_public_candidates:
        # Empty personal zones still allow public-zone casts, land plays,
        # and public activations on an opponent's permanent.
        if (_cast_candidates(host, seat) or _land_candidates(host, seat)
                or next(activation_offer_candidates(host, seat), None) is not None):
            return None
    elif zones["library"]:
        card = state.cards[zones["library"][-1]]
        if candidate_zone_cast_permission(host, seat, card) or host._compiled_land_play_permission(seat, card):
            return None
    return {
        "cast": [], "lands": [], "abilities": [], "mana_abilities": [], "special_actions": [],
        "actions": [*priority_actions_with_mana_undo(state, seat), _concede_offer(host, seat)],
        "diagnostic": {"unpayable": [], "unresolved_cost_semantics": []},
    }


def _pinned_characteristic_read_method(read):
    @wraps(read)
    def scoped(host, *args, **kwargs):
        with pinned_catalog_reads(getattr(host, "card_db", None)), characteristic_read_frame(host):
            return read(host, *args, **kwargs)
    return scoped


@_pinned_characteristic_read_method
def build_priority_action_catalog(
    host: ActionCatalogHost, seat: str
) -> dict[str, Any]:
    """Project executable offers without reimplementing action legality."""

    frame = _PRIORITY_CATALOG_FRAME.get()
    cache = frame[1] if frame is not None and frame[0] is host else None
    cache_key = _priority_catalog_cache_key(host, seat) if cache is not None else None
    if cache is not None and cache_key is not None and cache_key in cache:
        cloned = _clone_priority_catalog_value(cache[cache_key])
        if cloned is not None:
            return cloned

    from .activated_companion_action import companion_action_offer

    companion = companion_action_offer(host, seat)
    granted = [offer.to_dict() for _, offer in _granted_actions(host, seat).values()]
    pass_only = None if granted else _pass_only_actions(host, seat, companion)
    if pass_only is not None:
        if cache is not None and cache_key is not None:
            stored = _clone_priority_catalog_value(pass_only)
            if stored is not None:
                cache[cache_key] = stored
        return pass_only
    castable, cast_offers, cast_diagnostics = _cast_offers(host, seat)
    lands, land_offers = _land_offers(host, seat)
    abilities, mana_abilities, activation_offers, activation_diagnostics = (
        _ability_offers(host, seat)
    )
    turn_face_up, turn_face_up_offers = _turn_face_up_offers(host, seat)
    suspend, suspend_offers = _suspend_offers(host, seat)
    staged_cast, staged_cast_offers = _staged_cast_offers(host, seat)
    room_unlocks = _room_unlock_offers(host, seat)
    actions = priority_actions_with_mana_undo(host.state, seat)
    actions.extend(land_offers)
    actions.extend(cast_offers)
    actions.extend(activation_offers)
    actions.extend(turn_face_up_offers)
    actions.extend(suspend_offers)
    actions.extend(staged_cast_offers)
    actions.extend(room_unlocks)
    actions.extend(granted)
    companion_dict = companion.to_dict() if companion is not None else None
    if companion_dict is not None:
        actions.append(companion_dict)
    actions.append(_concede_offer(host, seat))
    special_actions = [
        *(row["card"] for row in granted),
        *turn_face_up,
        *suspend,
        *staged_cast,
        *(row["card"] for row in room_unlocks),
        *((companion_dict["card"],) if companion_dict is not None else ()),
    ]
    catalog = _assemble_priority_action_catalog(
        castable,
        lands,
        abilities,
        mana_abilities,
        special_actions,
        actions,
        cast_diagnostics,
        activation_diagnostics,
    )
    if cache is not None and cache_key is not None:
        stored = _clone_priority_catalog_value(catalog)
        if stored is not None:
            cache[cache_key] = stored
    return catalog


def concealed_face_down_exile_cards(state: GameState, actor: str) -> tuple[CardInstance, ...]:
    return tuple(
        card
        for player in state.players.values()
        for object_id in player.zones["exile"]
        if (card := state.cards[object_id]).face_down
        and card.zone == "exile"
        and actor not in face_down_exile_viewers(state, card)
    )


def _offer_uses_concealed_source(row: Any, concealed: frozenset[str]) -> bool:
    return _native_offer_uses_concealed_source(row, concealed)


def visible_decision_payload(
    state: GameState, actor: str, payload: Mapping[str, Any],
) -> dict[str, Any]:
    """Project retained offers without changing the decision used by replay."""

    result = dict(payload)
    concealed_refs = {
        identity: card.ref
        for card in concealed_face_down_exile_cards(state, actor)
        for identity in (card.ref, card.object_id)
    }
    if not concealed_refs:
        return result
    concealed = frozenset(concealed_refs)

    def filter_offers(context: Mapping[str, Any], fields: tuple[str, ...]) -> dict[str, Any]:
        result = dict(context)
        for field in fields:
            rows = result.get(field)
            if isinstance(rows, (list, tuple)):
                result[field] = _filter_concealed_offers(rows, concealed)
        return result

    result = filter_offers(result, ("legal_actions",))
    legal = result.get("legal")
    if isinstance(legal, Mapping):
        legal = filter_offers(
            legal, ("actions", "cast", "lands", "abilities", "mana_abilities", "special_actions"),
        )
        diagnostics = legal.get("diagnostic")
        if isinstance(diagnostics, Mapping):
            legal["diagnostic"] = filter_offers(
                diagnostics, ("unpayable", "unresolved_cost_semantics"),
            )
        result["legal"] = legal

    def opaque_choice(row: Any) -> Any:
        if isinstance(row, Mapping):
            for field in ("id", "ref", "object_id"):
                identity = row.get(field)
                if isinstance(identity, str) and identity in concealed:
                    return {"id": concealed_refs[identity], "name": "?"}
        return row

    for field in ("cards", "candidates", "objects", "options", "search_cards"):
        rows = result.get(field)
        if isinstance(rows, (list, tuple)):
            result[field] = [opaque_choice(row) for row in rows]
    return result


__all__ = [
    "ActionCatalogHost",
    "action_offer_signature_facts",
    "build_priority_action_catalog",
    "concealed_face_down_exile_cards",
    "priority_action_catalog_frame",
    "visible_decision_payload",
]
