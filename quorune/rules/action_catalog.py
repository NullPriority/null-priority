from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import Any, Protocol

from ..semantic_runtime.action_permissions import land_play_permission_options
from ..mana_undo import priority_actions_with_mana_undo
from ..util import unique_preserving_order
from ..model import CardInstance, GameState
from ..zone_object_state import face_down_exile_viewers
from ..characteristic_read_frames import characteristic_read_method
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
from .staged_cast_lifecycles import build_staged_cast_offer
from .room_unlock import build_room_unlock_offers


_STOCK_BUILD_ACTIVATION_OFFER = build_activation_offer
_STOCK_BUILD_ACTIVATION_OFFER_CODE = build_activation_offer.__code__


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
    player = host.state.players[seat]
    object_ids = unique_preserving_order(
        [
            *player.zones["hand"],
            *player.zones["command"],
            *(
                player.zones["library"][-1:]
                if player.zones["library"]
                and candidate_zone_cast_permission(host,
                    seat,
                    host.state.cards[player.zones["library"][-1]],
                )
                else []
            ),
            *[
                object_id
                for zone in ("graveyard", "exile")
                for owner in host.active_seats
                for object_id in host.state.players[owner].zones[zone]
                if candidate_zone_cast_permission(host,
                    seat, host.state.cards[object_id]
                )
            ],
        ]
    )
    return [host.state.cards[object_id] for object_id in object_ids]


def _cast_offers(
    host: ActionCatalogHost, seat: str
) -> tuple[list[str], list[dict[str, Any]], list[dict[str, Any]]]:
    castable: list[str] = []
    offers: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []
    for card in _cast_candidates(host, seat):
        for cast_method,face_name in offered_cast_methods(host,card):
            result = build_cast_offer(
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
    host: ActionCatalogHost, seat: str
) -> list[tuple[Any, Mapping[str, Any] | None]]:
    from .land_play_permissions import land_play_timing_matches, land_play_timing_window
    from ..semantic_runtime.entry_admission import creature_card_entry_is_prohibited

    timing = land_play_timing_window(host.state, seat)
    if timing is None or not land_play_permission_options(host, seat):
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
    candidates = _land_candidates(host, seat)
    lands = unique_preserving_order([card.ref for card, _face in candidates])
    face_counts = {
        ref: sum(1 for card, _face in candidates if card.ref == ref)
        for ref in lands
    }
    permission_options = land_play_permission_options(host, seat)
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
            ability.choices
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
    for object_id in host.state.players[seat].zones["hand"]:
        card = host.state.cards[object_id]
        offer = build_staged_cast_offer(host, seat, card)
        if offer is None:
            continue
        refs.append(card.ref)
        offers.append(offer.to_dict())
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


@characteristic_read_method
def build_priority_action_catalog(
    host: ActionCatalogHost, seat: str
) -> dict[str, Any]:
    """Project executable offers without reimplementing action legality."""

    from .activated_companion_action import companion_action_offer

    companion = companion_action_offer(host, seat)
    pass_only = _pass_only_actions(host, seat, companion)
    if pass_only is not None:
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
    if companion is not None:actions.append(companion.to_dict())
    actions.append(_concede_offer(host, seat))
    return {
        "cast": castable,
        "lands": lands,
        "abilities": abilities,
        "mana_abilities": mana_abilities,
        "special_actions": [*turn_face_up, *suspend, *staged_cast, *(row["card"] for row in room_unlocks), *((companion.to_dict()["card"],) if companion is not None else ())],
        "actions": actions,
        "diagnostic": {
            "unpayable": [
                row
                for row in [*cast_diagnostics, *activation_diagnostics]
                if row["status"] != "unresolved"
            ],
            "unresolved_cost_semantics": [
                row
                for row in [*cast_diagnostics, *activation_diagnostics]
                if row["status"] == "unresolved"
            ],
        },
    }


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
    if isinstance(row, str):
        return row in concealed
    if not isinstance(row, Mapping):
        return False
    for field in ("card", "source", "s"):
        source = row.get(field)
        if isinstance(source, str):
            return source in concealed
    operation, _, parameters = str(row.get("id") or "").partition(":")
    if operation in {"activate", "play-land", "cast"} or operation.startswith("cast-"):
        return parameters.split(":", 1)[0] in concealed
    return False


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
                result[field] = [
                    row for row in rows if not _offer_uses_concealed_source(row, concealed)
                ]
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
    "visible_decision_payload",
]
