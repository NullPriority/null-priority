from __future__ import annotations

from typing import Any

from ..semantic_runtime.action_permissions import land_play_permission_options
from ..zone_object_state import face_down_exile_viewers
from .action_catalog import ActionCatalogHost


_EXILE_ZONE = "".join(("ex", "ile"))


def _land_message(reason: str, *, active: str | None) -> str:
    if reason == "not_active_player":
        return (
            f"Not playable now. Seat {active or '?'} is the active player. "
            "Lands may be played only during your own main phase while the "
            "stack is empty."
        )
    if reason == "not_main_phase":
        return (
            "Not playable now. Lands may be played only during your own "
            "main phase while the stack is empty."
        )
    if reason == "stack_not_empty":
        return "Not playable now. A land cannot be played while the stack is not empty."
    if reason == "no_land_play_remaining":
        return "Not playable now. You have no land plays remaining this turn."
    if reason == "not_priority_player":
        return "Not playable now. Wait until you receive priority in this main phase."
    return (
        "Not playable through the current rules boundary. This card's land "
        "face or zone permission is not supported here."
    )


def _hand_area(host: ActionCatalogHost, seat: str, card: Any, faces: list) -> str | None:
    """Current access to this visible incarnation, independent of mana or priority.

    This display hint has no action, cost or capability. The live action catalog
    remains the only source of selectable commands.
    """
    from ..adventure import adventure_cast_permission
    from ..cast_lifecycles import current_fixed_zone_cast_designation
    from .activation.query import activation_actor_allowed
    from .casting.face_queries import candidate_zone_cast_permission

    if card.zone == _EXILE_ZONE:
        designation = current_fixed_zone_cast_designation(card) if card.owner == seat else None
        if designation is not None:
            return designation.kind.value
        if adventure_cast_permission(host, seat, card):
            return "adventure"
    if (candidate_zone_cast_permission(host, seat, card)
            or any(host._compiled_land_play_permission(seat, card, land_face=face) for face in faces)
            or (card.owner == seat and any(
                activation_actor_allowed(host, seat, card, ability)
                for ability in host._activated_abilities(card)
            ))):
        return card.zone
    return None


def projected_action_explanations(
    host: ActionCatalogHost,
    seat: str,
) -> dict[str, dict[str, Any]]:
    """Return hidden-safe reasons for the authenticated seat's own cards.

    These are explanatory projections, never executable offers. The browser
    displays them verbatim and does not reproduce Magic timing rules.
    """

    if seat not in host.state.players:
        return {}
    player = host.state.players[seat]
    result: dict[str, dict[str, Any]] = {}
    for zone in ("hand", "graveyard", _EXILE_ZONE, "library"):
        object_ids = (
            player.zones[zone][-1:]
            if zone == "library"
            else player.zones[zone]
        )
        for object_id in object_ids:
            card = host.state.cards[object_id]
            if card.owner != seat:
                continue
            if zone == _EXILE_ZONE and card.face_down and seat not in face_down_exile_viewers(host.state, card):
                continue
            if zone == 'library':
                from ..semantic_runtime.action_permissions import library_top_visibility
                if (seat not in card.known_to and seat not in card.revealed_to
                        and library_top_visibility(host, seat, seat) is None):
                    continue
            record = host.card_record(card)
            faces = host._land_play_faces(record) if record else []
            if not faces:
                continue
            reason: str | None = None
            if not host._compiled_land_play_permission(seat, card):
                reason = "unsupported_face_or_zone_permission"
            elif seat != host.state.active_player:
                reason = "not_active_player"
            elif host.state.phase not in {
                "precombat_main",
                "postcombat_main",
            }:
                reason = "not_main_phase"
            elif host.state.stack:
                reason = "stack_not_empty"
            elif not land_play_permission_options(host, seat):
                reason = "no_land_play_remaining"
            elif host.state.priority_player != seat:
                reason = "not_priority_player"
            if reason is None:
                continue
            result[card.ref] = dict(
                action="play_land",
                card=card.ref,
                status="unavailable",
                reason=reason,
                message=_land_message(
                    reason,
                    active=host.state.active_player,
                ),
            )
    # Never reuse a prior decision here. Revocation can occur without the
    # object moving, and a concealed card cannot disclose even a hint.
    for owner in host.state.players.values():
        for zone in ("graveyard", _EXILE_ZONE):
            for object_id in owner.zones[zone]:
                card = host.state.cards[object_id]
                if card.face_down and (zone != _EXILE_ZONE or seat not in face_down_exile_viewers(host.state, card)):
                    continue
                record = host.card_record(card)
                if record is None or card.is_token:
                    continue
                area = _hand_area(host, seat, card, host._land_play_faces(record))
                if area:
                    result.setdefault(card.ref, {})["hand_area"] = area
    for object_id in player.zones["battlefield"]:
        card = host.state.cards[object_id]
        if card.controller != seat:
            continue
        clauses = [
            clause for ability in host._activated_abilities(card)
            for clause in ability.uncompiled_costs if card.zone in ability.zones
        ]
        if clauses:
            result[card.ref] = {
                "status": "unresolved",
                "reason": "uncompiled_activation_cost",
                "message": "Unsupported activation cost · " + ", ".join(dict.fromkeys(clauses)),
            }
    return result


# Never publish proposal diagnostics, candidate references, or private payment data.
_ACTIVATION_MESSAGES = {
    "loyalty_already_activated": "Loyalty ability already used this turn",
    "already_activated_this_turn": "Activation limit reached this turn",
    "ability_already_activated_for_object": "Already used on this permanent",
    "exhaust_ability_already_activated": "Exhaust already used on this permanent",
    "insufficient_loyalty": "Not enough loyalty counters",
    "insufficient_source_counters": "Not enough counters to remove",
    "counter_placement_prohibited": "Loyalty counters cannot be added",
    "source_counter_placement_prohibited": "Counters cannot be added",
    "insufficient_life": "Not enough life to pay",
    "insufficient_energy": "Not enough energy to pay",
    "insufficient_mana": "Not enough available mana",
    "complex_mana_cost_unpayable": "No payable mana option",
    "source_tapped": "Already tapped",
    "summoning_sickness": "Summoning sickness",
    "untap_cost_unavailable": "Cannot pay the untap cost",
    "untap_cost_prohibited": "This permanent cannot untap",
    "mandatory_target_unavailable": "No legal target selection",
    "mandatory_cost_object_unavailable": "No eligible payment for this cost",
    "mandatory_untap_objects_unavailable": "Not enough eligible permanents to untap",
    "insufficient_random_discard_cards": "Not enough cards to discard",
    "insufficient_library_cards_for_mill": "Not enough cards to mill",
    "insufficient_library_cards_for_exile": "Not enough cards to exile",
    "sacrifice_source_prohibited": "This permanent cannot be sacrificed",
    "granting_equipment_payment_unpayable": "Cannot pay the Equipment cost",
    "station_cost_object_unavailable": "No eligible creature to station",
    "insufficient_crew_power": "Not enough power to crew",
    "insufficient_saddle_power": "Not enough power to saddle",
    "waterbend_unpayable": "Cannot pay the waterbend cost",
    "matching_discard_target_unavailable": "No legal combination of discard and target",
    "split_second": "Split second prevents activation",
    "fixed_public_activation_prohibition": "An effect prevents activation",
    "current_ability_fragment_prohibition": "An effect prevents activation",
    "loyalty_timing": "Requires your main phase and an empty stack",
    "sorcery_timing": "Requires your main phase and an empty stack",
    "only_during_upkeep": "Only during an upkeep step",
    "only_during_your_upkeep": "Only during your upkeep",
    "tap_cost_unpayable": "Cannot pay the tap cost",
    "untap_cost_unpayable": "Cannot pay the untap cost",
    "only_during_your_turn": "Only during your turn",
    "only_during_another_players_turn": "Only during another player's turn",
    "only_during_end_of_combat": "Only during the end of combat step",
    "only_before_attackers_are_declared": "Only before attackers are declared",
    "public_activation_step_window": "Cannot activate during this step",
    "requires_attached_to_creature": "Must be attached to a creature",
    "requires_delirium": "Requires delirium",
    "requires_citys_blessing": "Requires the city's blessing",
    "requires_no_charge_counters": "Requires no charge counters",
    "requires_three_lands_with_same_name": "Requires three lands with the same name",
    "requires_token_created_this_turn": "Create a token this turn first",
    "requires_opponent_lost_life_this_turn": "An opponent must have lost life this turn",
    "requires_own_instant_or_sorcery_cast_this_turn": "Cast an instant or sorcery this turn first",
    "uncompiled_cost": "This activation cost is unsupported",
    "wrong_controller": "You cannot activate this ability",
}


def _blocked_activation_message(host, seat, card, ability, result):
    from .activation.availability import loyalty_usage_block
    from ..activation_usage import ActivationLimit

    reason = result.reason
    # This lock is shared by every loyalty line. It remains the most useful
    # explanation even while a previously activated ability is on the stack.
    if ability.loyalty_delta is not None or ability.loyalty_x:
        usage = loyalty_usage_block(host, seat, card)
        if usage is not None:
            reason = usage[1]
    if ability.activation_limit is not None:
        from .activation.conditions import activation_condition_status

        _, condition = activation_condition_status(host, seat, ability, card)
        if condition in {"exhaust_ability_already_activated", "ability_already_activated_for_object",
                         "already_activated_this_turn"}:
            reason = condition
    if reason == "exhaust_ability_already_activated" and ability.activation_limit is ActivationLimit.POWER_UP_ONCE:
        return "Power up already used on this permanent"
    if reason == "mandatory_cost_object_unavailable" and len(ability.choices) == 1:
        choice = ability.choices[0]
        if choice.kind == "sacrifice_one":
            return "No eligible permanent to sacrifice"
    if reason in _ACTIVATION_MESSAGES:
        return _ACTIVATION_MESSAGES[reason]
    if result.status == "unresolved":
        return "This ability cannot be evaluated"
    if result.status == "unpayable" and reason == "unpayable":
        return "Cannot pay the activation cost"
    return "Activation requirements not met"


def present_equip_payments(host, seat: str, offers: list[dict]) -> None:
    """Annotate only a detached pilot grant. The stored offer and its form stay intact."""
    from ..turn_priority_owner import inspection_telemetry_scope
    from .activation.ability_kinds import activation_matches_cost_scope
    from .activation.equip_permissions import EQUIP_PAYMENT_OPTIONS
    from .activation.pricing import select_ordinary_activation_price
    from .activation.proposal import unique_activation_instance

    candidates = [
        offer for offer in offers
        if offer.get("action") == "activate" and offer.get("from") == "battlefield"
        and not offer.get("mana_ability") and offer.get("target_schema")
        and not any(key in offer for key in ("cost_options", "target_costs", EQUIP_PAYMENT_OPTIONS))
        and "cost_reduction_order" not in (offer.get("choice_schema") or {})
        and not (offer.get("form") or {}).get("variants")
    ]
    if not candidates:
        return
    with inspection_telemetry_scope(host.state):
        controlled = (host.state.cards[key] for key in host.state.players[seat].zones["battlefield"])
        sources = {card.ref: card for card in controlled
                   if card.controller == seat and not card.face_down and not card.phased_out}
        for offer in candidates:
            source = sources.get(offer.get("source"))
            if source is None:
                continue
            try:
                ability = unique_activation_instance(host._activated_abilities(source), offer.get("ability"))
                if (ability is None or ability.reconfigure or ability.chooses_activation_x
                        or not activation_matches_cost_scope(host, source, ability, "equip")):
                    continue
                price, _, _ = select_ordinary_activation_price(host, seat, source, ability)
            except ValueError:
                continue  # An uncertain presentation must never suppress an offered action.
            printed = {key: n for key, n in ability.mana.items() if n}
            current = {key: n for key, n in price.requirements.items() if n}
            if current != printed:
                offer["activation_mana"] = {
                    "kind": "equip", "printed": printed or {"GENERIC": 0}, "current": current or {"GENERIC": 0},
                }


def projected_activation_rows(host, card):
    """Controller-only inspection. Ask the same offer builder, without issuing a capability."""
    from ..turn_priority_owner import inspection_telemetry_scope

    with inspection_telemetry_scope(host.state):
        return _activation_rows(host, card)


def _activation_rows(host, card):
    from .activation.proposal import build_activation_offer
    from .activation.query import activation_actor_allowed

    seat = card.controller
    catalog = host._activated_abilities(card)
    rows = []
    for ability in catalog:
        if not activation_actor_allowed(host, seat, card, ability):
            continue
        result = build_activation_offer(host, seat, card, ability, _catalog=catalog)
        allowed = result.status == "payable" and result.offer is not None
        row = {"ref": ability.ability_id, "line": ability.line_index, "text": ability.oracle_line,
               "cost": ability.cost_text, "effect": ability.effect_text, "queueable": allowed}
        if not allowed:
            row["reason"] = _blocked_activation_message(host, seat, card, ability, result)
        rows.append(row)
    return rows


__all__ = ["present_equip_payments", "projected_action_explanations", "projected_activation_rows"]
