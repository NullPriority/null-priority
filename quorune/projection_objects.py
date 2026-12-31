"""Read-only object, mana, counter, and commander-damage projection helpers."""

from __future__ import annotations

from typing import Any, Mapping

from .attachments import attachment_target_ref
from .cast_lifecycles import FixedCastLifecycleKind, current_fixed_zone_cast_designation
from .commander import commander_damage_source
from .commander_cast_counts import command_zone_tax
from .continuous_effect_state import active_resolution_effects, is_fixed_target_color_effect
from .counter_state import player_counter_snapshot
from .card_inspection_projection import _project_permanent_designations
from .model import CardInstance, GameState, PlayerState
from .native_rules import native as _native
from .rules.copied_flip_faces import current_flipped_status
from .util import truncate

_DISPLAY_FIELDS = (
    ("name", "n", True), ("mana_cost", "m", True), ("mana_value", "mv", True),
    ("type_line", "t", True), ("oracle_text", "o", True), ("power", "p", False),
    ("toughness", "q", False), ("keywords", "k", False),
)
_NATIVE_MERGE_DISPLAY = getattr(_native, "merge_projected_card_display", None)


def _public_mana_detail(player: Any) -> list[dict[str, Any]]:
    """Project public mana lot metadata without private source refs or identities."""
    from .mana_provenance import mana_origin_lots
    from .mana_spend_rules import public_mana_restriction_label

    try:
        lots = mana_origin_lots(player)
    except ValueError:
        return []
    if not any(lot.has_payment_traits for lot in lots):
        return []
    grouped: dict[tuple[str, str, bool, bool, str | None], int] = {}
    for lot in lots:
        retention = lot.retention if lot.retention is not None else "step"
        label = public_mana_restriction_label(lot.restriction)
        for color, amount in lot.bundle:
            if amount <= 0:
                continue
            key = (color, retention, bool(lot.snow), bool(lot.treasure), label)
            grouped[key] = grouped.get(key, 0) + amount
    color_order = {c: i for i, c in enumerate("WUBRGC")}
    result: list[dict[str, Any]] = []
    for (color, retention, snow, treasure, label), amount in sorted(
        grouped.items(),
        key=lambda item: (color_order.get(item[0][0], 9), item[0][1], item[0][2], item[0][3], item[0][4] or ""),
    ):
        entry: dict[str, Any] = {
            "color": color,
            "amount": amount,
            "retention": retention,
        }
        if snow:
            entry["snow"] = True
        if treasure:
            entry["treasure"] = True
        if label:
            entry["restriction_label"] = label
        result.append(entry)
    return result


def _commander_damage_rows(
    state: GameState,
    received: Mapping[str, int],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for damage_key, amount in sorted(received.items()):
        if amount <= 0:
            continue
        source = commander_damage_source(state, damage_key)
        rows.append(
            {
                "cid": (
                    damage_key[:8]
                    if source is None or source.legacy_oracle_identity
                    else damage_key
                ),
                "n": source.printed_name if source is not None else damage_key[:8],
                **(
                    {"owner": source.owner}
                    if source is not None and not source.legacy_oracle_identity
                    else {}
                ),
                "amount": amount,
            }
        )
    return rows


def _generic_player_counter_rows(player: PlayerState) -> dict[str, int]:
    return {
        name: amount
        for name, amount in player_counter_snapshot(player).items()
        if name not in {"poison", "energy"}
    }


def _populate_visible_object(
    obj: dict[str, Any],
    projector: Any,
    card: CardInstance,
    principal: str,
    resolution_effects: Any,
) -> dict[str, Any] | None:
    if card.object_kind == "emblem":
        obj.update(projector._emblem_display(card))
        return None
    if (card.permanent_composition is not None and not card.face_down
            and not card.permanent_composition.melded_face
            and not card.permanent_composition.parts[0].card_state.get("face_down")
            and not card.permanent_composition.parts[0].card_state.get("hidden_after_owner_left")):
        obj["cid"] = card.permanent_composition.parts[0].card_state["oracle_id"][:8]
    else:
        obj["cid"] = card.oracle_id[:8]
    projector._add_activation_rows(obj, card, principal)
    if card.printing is not None:
        obj["printing"] = card.printing.to_dict()
    effective = projector._effective(card)
    if card.face_down:
        try:
            record = projector.card_db.by_oracle_id(card.oracle_id)
            obj["n"] = record.name
        except KeyError:
            obj["n"] = card.printed_name
    else:
        obj["n"] = effective["n"]
    characteristic_override = bool(
        effective.get("_characteristic_override")
        or resolution_effects
        or card.annotations.get("copy_overrides")
        or card.annotations.get("continuous_add_types")
        or card.annotations.get("continuous_add_subtypes")
        or card.annotations.get("until_end_of_turn")
        or card.temporary_keywords
    )
    if "room_doors" in effective:
        obj["room_doors"] = effective["room_doors"]
    if card.active_face or effective.get("face") is not None or characteristic_override or "room_doors" in effective:
        obj["m"] = effective.get("m", "")
        obj["t"] = effective.get("t", "")
        obj["o"] = truncate(
            str(effective.get("o") or "").replace("\n", " / "),
            520,
        )
        if effective.get("p") is not None:
            obj["p"] = effective["p"]
        if effective.get("q") is not None:
            obj["q"] = effective["q"]
        if effective.get("k") and (card.zone != "battlefield" or card.face_down):
            obj["k"] = list(effective["k"])
        if effective.get("face") is not None:
            obj["face"] = effective["face"]
    if card.zone == "battlefield" and not card.face_down:
        # Announced entry colors remain public on this permanent. Never copy
        # an annotation map or consult a face-down or departed incarnation.
        color = card.annotations.get("chosen_color")
        if isinstance(color, str) and color in ("W", "U", "B", "R", "G"):
            obj["chosen_color"] = color
        projector._add_battlefield_details(obj, card, effective)
    return effective


def _populate_face_down_object(
    obj: dict[str, Any],
    projector: Any,
    card: CardInstance,
    public_characteristics: bool,
) -> None:
    obj["fd"] = 1
    if public_characteristics:
        from .morph import public_face_down_status
        if status := public_face_down_status(card):
            method, base = status
            obj["fd_method"] = method
            # Listed values precede continuous effects. Keep internal
            # ability fragments out of both stack and permanent views.
            obj["fd_base"] = {key: base[key] for key in (
                "name", "mana_cost", "mana_value", "text", "supertypes",
                "card_types", "subtypes", "colors", "abilities", "power", "toughness",
            )}
        if card.zone == "battlefield":
            obj["fd_entry_order"] = card.zone_timestamp
            if projector._attacked_last_turn(card):
                obj["fd_attacked_last_turn"] = True
        elif card.zone == "stack":
            obj["fd_cast_order"] = card.zone_timestamp
    if card.zone == "exile" and (designation := current_fixed_zone_cast_designation(card)):
        if designation.kind is FixedCastLifecycleKind.FORETELL:
            obj["foretold"] = True
            obj["foretell_order"] = card.zone_timestamp
            # A printed cost can identify a hidden card. Only disclose
            # an additional price when we can verify it is nonprinted.
            try:
                printed = projector.card_db.by_oracle_id(card.oracle_id)
            except KeyError:
                printed = None
            if printed is not None and isinstance(printed.oracle_text, str):
                from .cast_lifecycles import compile_fixed_cast_lifecycle

                prices = {
                    spec.cost_text for index, line in enumerate(printed.oracle_text.splitlines())
                    if line.strip().startswith("Foretell ")
                    and (spec := compile_fixed_cast_lifecycle(
                        material_line=line, oracle_line=line, line_index=index,
                    )) is not None
                }
                if designation.lifecycle is not None and designation.lifecycle.cost_text not in prices:
                    obj["foretell_cost"] = designation.lifecycle.cost_text


def _populate_object_counters_and_relations(
    obj: dict[str, Any],
    projector: Any,
    card: CardInstance,
    visible: bool,
) -> None:
    if card.counters:
        obj["ctr"] = dict(card.counters)
    if card.marked_damage:
        obj["dmg"] = card.marked_damage
        if card.zone == "battlefield" and (sources := projector._marked_damage_sources(card)):
            obj["damage_sources"] = sources
    if card.regeneration_shields:
        obj["regen"] = card.regeneration_shields
    if card.is_token:
        obj["tok"] = 1
    if card.is_commander:
        obj["cmd"] = 1
        if card.zone == "command":
            tax = command_zone_tax(projector.state, card.owner, card)
            if tax:
                obj["cmd_tax"] = tax
        if visible and card.commander_designation_id is not None:
            obj["cmd_id"] = card.commander_designation_id
    if card.controller != card.owner:
        obj["ctl"] = card.controller
        if card.zone == "battlefield":
            obj["owner"] = card.owner
    if card.attached_to:
        obj["at"] = (
            attachment_target_ref(
                projector.state.cards,
                projector.state.players,
                card,
            )
            or card.attached_to
        )
    if card.attacking:
        obj["atk"] = card.attacking
    goaders = (
        projector.goading_players_resolver(card)
        if projector.goading_players_resolver is not None and card.zone == "battlefield" and card.attachments
        else tuple(designation.player for designation in card.goaded_by)
    )
    if goaders:
        obj["goad"] = sorted(goaders)
    _project_permanent_designations(obj, card, visible=visible, cards=projector.state.cards, is_public=projector._event_card_public)
    if card.zone == 'battlefield' and not card.phased_out and getattr(projector.state, 'soulbond_pairs', None):
        from .soulbond_state import paired_object_identity
        partner = paired_object_identity(projector.state, card)
        if partner is not None:
            obj['paired_with'] = projector.state.cards[partner.object_id].ref
    if card.zone == 'battlefield' and 'prepared_designation' in card.annotations:
        from .preparation import prepared_designation
        obj['prepared'] = prepared_designation(card) is not None
    if card.class_level is not None:
        obj["class_level"] = card.class_level
    if card.unearthed:
        obj["unearthed"] = True
    if card.battle_protector:
        obj["protect"] = card.battle_protector


def project_object(
    projector: Any,
    card: CardInstance,
    principal: str,
    *,
    public_hand: bool = False,
    known_library_top: bool = False,
) -> dict[str, Any]:
    if principal not in {"analyst", "admin"}:
        if (process_view := projector._process_draw_view(card, principal)) is not None and process_view.get("face_down"):
            return {
                "n": "?",
                "fd": 1,
                "held_during": process_view["held_during"],
                "reveal_deferred": process_view["reveal_deferred"],
                "owner_visible_slot": process_view["owner_visible_slot"],
                "characteristics": dict(process_view["characteristics"]),
            }
    visible = (
        (public_hand and card.zone == "hand")
        or (known_library_top and card.zone == "library")
        or projector._card_visible(card, principal)
    )
    public_characteristics = card.zone in {"battlefield", "stack"}
    resolution_effects = active_resolution_effects(projector.state, card) if visible or public_characteristics else ()
    effective = None
    obj: dict[str, Any] = {"id": card.ref}
    if visible:
        effective = _populate_visible_object(obj, projector, card, principal, resolution_effects)
    else:
        obj["n"] = "?"
    if card.zone == "battlefield" and effective is not None and not card.face_down and effective["k"]:
        # Use evaluated abilities so grants, counters and lost abilities are reflected.
        obj["k"] = list(effective["k"])
    # Custom tokens do not have a reusable printed definition. Publish their
    # evaluated color here for every authorized view, just like other public
    # battlefield characteristics. Never use the hidden face as a substitute.
    if card.zone == "battlefield" and card.is_token and visible and not card.face_down and effective is not None:
        obj["colors"] = list(effective.get("colors") or ())
    elif public_characteristics and any(is_fixed_target_color_effect(effect) for effect in resolution_effects):
        obj["colors"] = (effective if effective is not None else projector._effective(card))["colors"]
    if card.zone == "battlefield":
        # CR 110.5 and 710.3. Status stays public independently of the
        # current copy model, face visibility and tapped orientation.
        if card.tapped:
            obj["tap"] = 1
        if current_flipped_status(projector, card):
            obj["flip"] = 1
    from .rules.name_stickers import PLACEMENTS, placement_view

    if visible and PLACEMENTS in card.annotations:
        if markers := placement_view(card):
            obj["stickers"] = markers
    if card.face_down:
        _populate_face_down_object(obj, projector, card, public_characteristics)
    _populate_object_counters_and_relations(obj, projector, card, visible)
    return obj


__all__ = [
    "_DISPLAY_FIELDS",
    "_NATIVE_MERGE_DISPLAY",
    "_commander_damage_rows",
    "_generic_player_counter_rows",
    "_public_mana_detail",
    "project_object",
]
