"""Read-only fields for an authorized card inspector."""

from __future__ import annotations

import re
from typing import Any, Callable, Mapping, Sequence

from .continuous_effect_model import ContinuousEffect, Layer
from .conditional_exile_model import (
    CONDITIONAL_EXILE_BINDINGS, conditional_return_objects, source_conditional_bindings,
)
from .object_query import exact_numeric_characteristic
from .counter_names import power_toughness_counter_modifier
from .model import CardInstance
from .riot import RIOT_ENTRY_HANDLER_ID, RIOT_GRANTED_COMPONENT_PREFIX
from .util import truncate


def oracle_fields(text: str) -> dict[str, str]:
    compact = text.replace("\n", " / ")
    return {"o": truncate(compact, 520), **({"o_full": text} if len(compact) > 520 else {})}


def remember_printed_values(card: CardInstance, display: dict[str, Any]) -> bool:
    if card.zone != "battlefield" or card.face_down or card.phased_out:
        return False
    display["_printed_rules"] = display["o"]
    display["_printed_stats"] = (display["p"], display["q"])
    display["_printed_keywords"] = display["k"]
    return True


def remember_effective_values(
    display: dict[str, Any], evaluated: Mapping[str, Any], fallback_effects: list[ContinuousEffect] | None,
) -> None:
    if effects := evaluated.get("_display_effects") or fallback_effects:
        display["_display_effects"] = effects
    if fragments := evaluated.get("ability_fragments"):
        display["_ability_fragments"] = tuple(fragments)
    display["_current_non_keyword_abilities"] = bool(evaluated.get("activated_abilities") or evaluated.get("ability_fragments"))


def _inspectable_merge(card: CardInstance) -> bool:
    storage = card.permanent_composition
    return bool(storage and storage.merges and not storage.melded_face and not card.phased_out
                and (card.face_down or not any(part.card_state.get("face_down") for part in storage.parts)))


def _public_components(card: CardInstance) -> list[dict[str, Any]]:
    """Only current, face-up copiable characteristics. Never serialize physical snapshots."""
    storage = card.permanent_composition
    if card.face_down or not _inspectable_merge(card):
        return []
    # Copy display fields verbatim. Only the rules engine interprets them.
    names = {"name": "n", "oracle_text": "o", "mana_cost": "m", "type_line": "t"}
    return [
        {**{wire: part.copiable_values.get(key, "") for key, wire in names.items()},
         "k": list(part.copiable_values.get("keywords") or ())}
        for part in storage.parts
    ]


def _rule_changes(
    card: CardInstance, effects: tuple[ContinuousEffect, ...], public_source: Callable[[str], dict[str, str]],
    current: str, keywords: set[str], printed_keywords: set[str],
) -> list[dict[str, Any]]:
    """Describe applied operations without forwarding arbitrary descriptors or source identities."""
    rows = []
    for effect in effects:
        if effect.layer not in (Layer.ABILITY, Layer.TEXT):
            continue
        for operation in effect.operations:
            op = operation.op
            if op == "remove_all_abilities":
                rows.clear()
            elif op not in {"add_ability", "remove_ability", "prohibit_ability", "replace_text", "add_rules_text"}:
                continue
            row = {"operation": op, "duration": effect.duration.value, "origin": effect.origin.value}
            if op in {"add_ability", "remove_ability", "prohibit_ability"}:
                key = operation.value.casefold()
                if (key in keywords) != (op == "add_ability"):
                    continue
                if op != "add_ability" and key not in printed_keywords:
                    continue
                if (card.object_id, card.logical_object_id, key) in effect.denied_keyword_grants:
                    continue
                row["value"] = operation.value
            elif op == "add_rules_text":
                if operation.value not in current.splitlines():
                    continue
                row["value"] = operation.value
            elif op == "replace_text":
                after = operation.value["to"]
                if after not in current:
                    continue
                # Do not project replacement strings from a private descriptor.
            if effect.origin.value == "replacement":
                # Replacement grants store the effect identity, not an object ID. Only the
                # intrinsic Riot contract binds that identity to this entering permanent.
                if effect.source_id.startswith(f"{RIOT_ENTRY_HANDLER_ID}:{card.ref}:"):
                    row["mechanic"] = "Riot"
                    if f":{RIOT_GRANTED_COMPONENT_PREFIX}" not in effect.source_id:
                        row.update(public_source(card.object_id))
            elif effect.effect_id == f"{card.object_id}:keyword-counters":
                row["origin"] = "counter"
            elif effect.effect_id != f"{card.object_id}:keywords":
                row.update(public_source(effect.source_id))
            rows.append(row)
    return rows


_PUBLIC_ZONE_WIRE = {
    "battlefield": "bf",
    "graveyard": "gy",
    "exile": "ex",
    "command": "cmd",
}


_WARS_TOLL_ATTACK_LINE = (
    "if a creature an opponent controls attacks, all creatures that opponent controls attack if able."
)
_OPPONENTS_ATTACK_EACH_COMBAT_LINE = (
    "creatures your opponents control attack each combat if able."
)
_ENCHANTED_CANT_ATTACK_BLOCK_RE = re.compile(
    r"^enchanted creature can't (attack or block|attack|block)\.$"
)
_ATTACK_TAX_LINE_RE = re.compile(
    r"^creatures can't attack you( or planeswalkers you control)? unless their controller pays "
    r"(\{[^}]+\}) for each creature they control that's attacking you\.$"
)
_ATTACK_TAX_PW_LINE_RE = re.compile(
    r"^creatures can't attack you or planeswalkers you control unless their controller pays "
    r"(\{[^}]+\}) for each of those creatures(?:,.*)?\.$"
)


def _is_type(effective: Mapping[str, Any], card_type: str) -> bool:
    type_line = str(effective.get("t") or "").casefold()
    left = type_line.split("—", 1)[0].split(" // ", 1)[0]
    return card_type in left.split()


def _abilities_removed(effective: Mapping[str, Any]) -> bool:
    effects = effective.get("_display_effects") or ()
    wiped = False
    for effect in effects:
        if effect.layer is not Layer.ABILITY:
            continue
        for op in effect.operations:
            if op.op == "remove_all_abilities":
                wiped = True
            elif op.op == "add_rules_text":
                wiped = False
    return wiped


def _matches_basic_object_query(
    card: CardInstance, effective: Mapping[str, Any], query: Any,
) -> bool:
    """Read-only membership check for live public battlefield object queries."""
    if query is None:
        return False
    zones = getattr(query, "zones", None)
    if zones and card.zone not in zones:
        return False
    if card.phased_out and not getattr(query, "include_phased_out", False):
        return False
    controller = getattr(query, "controller", None)
    if controller is not None and card.controller != controller:
        return False
    owner = getattr(query, "owner", None)
    if owner is not None and card.owner != owner:
        return False
    excluded = getattr(query, "excluded_controllers", ()) or ()
    if card.controller in excluded:
        return False
    exclude_ref = getattr(query, "exclude_ref", None)
    if exclude_ref is not None and card.ref == exclude_ref:
        return False
    type_line = str(effective.get("t") or "").casefold()
    type_left, _, subtype_right = type_line.split(" // ", 1)[0].partition("—")
    card_types = set(type_left.split())
    subtypes = set(subtype_right.split())
    types_all = {t.casefold() for t in (getattr(query, "types_all", ()) or ())}
    if types_all and not types_all <= card_types:
        return False
    types_any = {t.casefold() for t in (getattr(query, "types_any", ()) or ())}
    if types_any and not (types_any & card_types):
        return False
    types_none = {t.casefold() for t in (getattr(query, "types_none", ()) or ())}
    if types_none and (types_none & card_types):
        return False
    subtypes_any = {s.casefold() for s in (getattr(query, "subtypes_any", ()) or ())}
    if subtypes_any and not (subtypes_any & subtypes):
        return False
    subtypes_none = {s.casefold() for s in (getattr(query, "subtypes_none", ()) or ())}
    if subtypes_none and (subtypes_none & subtypes):
        return False
    colors = {str(c).upper() for c in (effective.get("colors") or ())}
    colors_any = {c.upper() for c in (getattr(query, "colors_any", ()) or ())}
    if colors_any and not (colors_any & colors):
        return False
    colors_none = {c.upper() for c in (getattr(query, "colors_none", ()) or ())}
    if colors_none and (colors_none & colors):
        return False
    keywords = {str(k).casefold() for k in (effective.get("k") or ())}
    keywords_any = {k.casefold() for k in (getattr(query, "keywords_any", ()) or ())}
    if keywords_any and not (keywords_any & keywords):
        return False
    keywords_none = {k.casefold() for k in (getattr(query, "keywords_none", ()) or ())}
    if keywords_none and (keywords_none & keywords):
        return False
    token_flag = getattr(query, "token", None)
    if token_flag is not None and bool(card.is_token) != bool(token_flag):
        return False
    return True


def _matches_declaration_predicate(
    card: CardInstance, effective: Mapping[str, Any], predicate: Any,
) -> bool:
    if predicate is None:
        return True
    type_line = str(effective.get("t") or "").casefold()
    type_left, _, subtype_right = type_line.split(" // ", 1)[0].partition("—")
    card_types = set(type_left.split())
    subtypes = set(subtype_right.split())
    colors = {str(c).upper() for c in (effective.get("colors") or ())}
    keywords = {str(k).casefold() for k in (effective.get("k") or ())}
    for field, actual, norm in (
        ("types", card_types, str.casefold),
        ("supertypes", card_types, str.casefold),
        ("subtypes", subtypes, str.casefold),
        ("colors", colors, str.upper),
        ("keywords", keywords, str.casefold),
    ):
        want_any = {norm(v) for v in (getattr(predicate, f"{field}_any", ()) or ())}
        if want_any and not (want_any & actual):
            return False
        want_none = {norm(v) for v in (getattr(predicate, f"{field}_none", ()) or ())}
        if want_none and (want_none & actual):
            return False
    token_flag = getattr(predicate, "token", None)
    if token_flag is not None and bool(card.is_token) != bool(token_flag):
        return False
    tapped_flag = getattr(predicate, "tapped", None)
    if tapped_flag is not None and bool(card.tapped) != bool(tapped_flag):
        return False
    enchanted_flag = getattr(predicate, "enchanted", None)
    if enchanted_flag is not None and bool(card.attachments) != bool(enchanted_flag):
        return False
    goaded_flag = getattr(predicate, "goaded", None)
    if goaded_flag is not None and bool(card.goaded_by) != bool(goaded_flag):
        return False
    return True


def _external_rule_row(
    operation: str,
    value: str,
    *,
    duration: str,
    origin: str,
    public_source: Callable[[str], dict[str, str]],
    source_id: str | None = None,
    category: str | None = None,
    match: str | None = None,
    seat: str | None = None,
) -> dict[str, Any]:
    """Build a privacy-safe external restriction/requirement/tax/prevention row."""
    row: dict[str, Any] = {
        "operation": operation,
        "value": value,
        "duration": duration,
        "origin": origin,
    }
    if category:
        row["category"] = category
    if seat:
        row["seat"] = seat
    # Strictly resolve source metadata through public_source; never leak hidden sources.
    if source_id:
        source = public_source(source_id)
        if source:
            row.update(source)
            if match:
                row["match"] = match
    return row


def _declaration_rule_rows(
    rule: Any,
    *,
    duration: str,
    origin: str,
    public_source: Callable[[str], dict[str, str]],
    source_id: str | None,
    expires_on_next_turn_of: str | None = None,
    block_opponents_of: str | None = None,
    forbid_activations: bool = False,
) -> list[dict[str, Any]]:
    from .declaration_fragments import DeclarationRequirementTemplate, DeclarationRestrictionTemplate

    rows: list[dict[str, Any]] = []
    if isinstance(rule, DeclarationRequirementTemplate):
        kind = rule.kind
        if kind == "attack_each_combat":
            if expires_on_next_turn_of:
                rows.append(_external_rule_row(
                    "requirement",
                    f"Must attack a player other than {expires_on_next_turn_of} if able",
                    duration=duration, origin=origin, public_source=public_source,
                    source_id=source_id, category="combat", match="attack", seat=expires_on_next_turn_of,
                ))
            else:
                rows.append(_external_rule_row(
                    "requirement", "Must attack if able",
                    duration=duration, origin=origin, public_source=public_source,
                    source_id=source_id, category="combat", match="attack",
                ))
        elif kind == "attack_specific_player" and rule.defender:
            rows.append(_external_rule_row(
                "requirement", f"Must attack {rule.defender} if able",
                duration=duration, origin=origin, public_source=public_source,
                source_id=source_id, category="combat", match="attack", seat=rule.defender,
            ))
        elif kind == "block_each_combat":
            rows.append(_external_rule_row(
                "requirement", "Must block if able",
                duration=duration, origin=origin, public_source=public_source,
                source_id=source_id, category="combat", match="block",
            ))
        elif kind == "must_be_blocked":
            rows.append(_external_rule_row(
                "requirement", "Must be blocked if able",
                duration=duration, origin=origin, public_source=public_source,
                source_id=source_id, category="combat", match="must be blocked",
            ))
        elif kind == "all_able_blockers":
            rows.append(_external_rule_row(
                "requirement", "All creatures able to block this must do so",
                duration=duration, origin=origin, public_source=public_source,
                source_id=source_id, category="combat", match="able to block",
            ))
    elif isinstance(rule, DeclarationRestrictionTemplate):
        from .rules.temporary_declaration_restrictions import _SECTOR_BLOCK

        if rule == _SECTOR_BLOCK:
            return [_external_rule_row(
                "restriction", "If in a sector, can be blocked only by creatures in that sector",
                duration=duration, origin=origin, public_source=public_source,
                source_id=source_id, category="combat", match="same sector",
            )]
        decls = set(rule.declarations)
        if rule.mode == "prohibit":
            if rule.scope == "source_option":
                if "block" in decls:
                    text = (
                        "Can't be blocked by opponents' creatures"
                        if block_opponents_of else "Can't be blocked"
                    )
                    rows.append(_external_rule_row(
                        "restriction", text,
                        duration=duration, origin=origin, public_source=public_source,
                        source_id=source_id, category="combat", match="can't be blocked",
                        seat=block_opponents_of,
                    ))
                if "attack" in decls:
                    rows.append(_external_rule_row(
                        "restriction", "Can't attack designated permanent",
                        duration=duration, origin=origin, public_source=public_source,
                        source_id=source_id, category="combat", match="can't attack",
                    ))
            else:
                if {"attack", "block"} <= decls:
                    text, match = "Can't attack or block", "can't attack or block"
                elif "attack" in decls:
                    text, match = "Can't attack", "can't attack"
                elif "block" in decls:
                    text, match = "Can't block", "can't block"
                else:
                    text, match = "", ""
                if text:
                    rows.append(_external_rule_row(
                        "restriction", text,
                        duration=duration, origin=origin, public_source=public_source,
                        source_id=source_id, category="combat", match=match,
                    ))
        elif rule.mode == "minimum_total_selections" and rule.count > 1:
            for decl in rule.declarations:
                rows.append(_external_rule_row(
                    "restriction", f"Can't {decl} alone",
                    duration=duration, origin=origin, public_source=public_source,
                    source_id=source_id, category="combat", match=f"{decl} alone",
                ))
        elif rule.mode == "maximum_total_selections" and rule.count == 1:
            for decl in rule.declarations:
                rows.append(_external_rule_row(
                    "restriction", f"Can only {decl} alone",
                    duration=duration, origin=origin, public_source=public_source,
                    source_id=source_id, category="combat", match=f"{decl} alone",
                ))
    if forbid_activations:
        rows.append(_external_rule_row(
            "restriction", "Can't activate abilities",
            duration=duration, origin=origin, public_source=public_source,
            source_id=source_id, category="activation", match="can't be activated",
        ))
    return rows


def _static_fallback_rows(
    card: CardInstance,
    card_effective: Mapping[str, Any],
    source: CardInstance,
    source_effective: Mapping[str, Any],
    *,
    public_source: Callable[[str], dict[str, str]],
) -> list[dict[str, Any]]:
    """Exact-line fallback for uncompiled static rules (e.g. War's Toll) respecting Layer 6 wipes."""
    if _abilities_removed(source_effective) or not _is_type(card_effective, "creature"):
        return []
    oracle = str(source_effective.get("o") or "")
    if not oracle:
        return []
    rows: list[dict[str, Any]] = []
    is_opponent = card.controller != source.controller
    is_attached = source.attached_to == card.object_id
    for raw_line in oracle.splitlines():
        line = " ".join(raw_line.casefold().split())
        if not line:
            continue
        if is_opponent and line == _WARS_TOLL_ATTACK_LINE:
            rows.append(_external_rule_row(
                "requirement", "Must attack if able if another creature you control attacks",
                duration="while_source_present", origin="static_ability",
                public_source=public_source, source_id=source.object_id,
                category="combat", match="attack if able",
            ))
        elif is_opponent and line == _OPPONENTS_ATTACK_EACH_COMBAT_LINE:
            rows.append(_external_rule_row(
                "requirement", "Must attack if able",
                duration="while_source_present", origin="static_ability",
                public_source=public_source, source_id=source.object_id,
                category="combat", match="attack each combat if able",
            ))
        elif is_attached and (match := _ENCHANTED_CANT_ATTACK_BLOCK_RE.fullmatch(line)):
            what = match.group(1)
            rows.append(_external_rule_row(
                "restriction", f"Can't {what}",
                duration="while_source_present", origin="attachment",
                public_source=public_source, source_id=source.object_id,
                category="combat", match=f"can't {what}",
            ))
        elif is_opponent and (match := _ATTACK_TAX_LINE_RE.fullmatch(line)):
            includes_pw = bool(match.group(1))
            cost = match.group(2).upper()
            target = f"{source.controller} or their planeswalkers" if includes_pw else source.controller
            rows.append(_external_rule_row(
                "tax", f"Pay {cost} to attack {target}",
                duration="while_source_present", origin="static_ability",
                public_source=public_source, source_id=source.object_id,
                category="combat", match="unless their controller pays",
                seat=source.controller,
            ))
        elif is_opponent and (match := _ATTACK_TAX_PW_LINE_RE.fullmatch(line)):
            cost = match.group(1).upper()
            rows.append(_external_rule_row(
                "tax", f"Pay {cost} to attack {source.controller} or their planeswalkers",
                duration="while_source_present", origin="static_ability",
                public_source=public_source, source_id=source.object_id,
                category="combat", match="unless their controller pays",
                seat=source.controller,
            ))
    return rows


def build_card_inspection(
    card: CardInstance, effective: Mapping[str, Any], obj: Mapping[str, Any],
    public_source: Callable[[str], dict[str, str]],
    counter_origins: Callable[[CardInstance, str, int], list[dict[str, Any]]] | None = None,
    *,
    external_rules: Sequence[Mapping[str, Any]] | Callable[[], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    effects = effective.get("_display_effects", ())
    ability_operations = [op.op for effect in effects if effect.layer is Layer.ABILITY for op in effect.operations]
    current = effective["o"]
    printed = effective.get("_printed_rules", current)
    changes: dict[str, Any] = {}
    if ability_operations or effective["k"] != effective.get("_printed_keywords", effective["k"]):
        changes["keywords"] = list(effective["k"])
    if "remove_all_abilities" in ability_operations and not effective.get("_current_non_keyword_abilities"):
        # Layer six can grant fresh abilities after a wipe. The underlying Oracle field still
        # contains removed rules, so publish only later grants alongside the evaluated keywords.
        grants = []
        for effect in effects:
            if effect.layer is Layer.ABILITY:
                for op in effect.operations:
                    if op.op == "remove_all_abilities":
                        grants.clear()
                    elif op.op == "add_rules_text" and op.value in current.splitlines():
                        grants.append(op.value)
        changes.update(text_mode="override", text="\n".join(dict.fromkeys(grants)))
    elif any(op not in {"add_ability", "add_rules_text"} for op in ability_operations):
        changes["text_mode"] = "unavailable"
    elif current != printed:
        changes.update(text_mode="override", text=current)
    if (card.is_token and current and "text_mode" not in changes
            and current.replace("\n", " / ") != obj.get("o")):
        changes.update(text_mode="override", text=current)
    rows = _rule_changes(
        card, effects, public_source, current, {k.casefold() for k in effective["k"]},
        {k.casefold() for k in effective.get("_printed_keywords", ())},
    ) if effects else []
    if external_rules is not None:
        extra = external_rules() if callable(external_rules) else external_rules
        if extra:
            rows.extend(dict(item) for item in extra)
    if rows:
        changes["changes"] = rows
    if (card.permanent_composition and not card.annotations.get("copy_overrides")
            and (parts := _public_components(card)) and parts[0]["n"] == effective["n"]):
        changes["components"] = parts
    if "p" not in obj or "q" not in obj:
        return changes

    base = effective.get("_printed_stats", (None, None))
    reasons = []
    for effect in effects:
        if effect.layer not in {Layer.COPY, Layer.POWER_TOUGHNESS}:
            continue
        source = public_source(effect.source_id)
        for operation in effect.operations:
            if effect.layer is Layer.COPY and operation.op != "copy_values":
                continue
            row: dict[str, Any] = {"operation": operation.op, "duration": effect.duration.value}
            if operation.op in {"modify_power_toughness", "set_power_toughness"}:
                row.update(p=operation.value[0], q=operation.value[1])
            elif operation.op == "set_power":
                row["p"] = operation.value
            elif operation.op == "set_toughness":
                row["q"] = operation.value
            row.update(source)
            if effect.origin.value == "replacement":
                row["origin"] = "replacement"
            reasons.append(row)
    counter_delta = [power_toughness_counter_modifier(card.counters, stat) for stat in ("power", "toughness")]
    if any(counter_delta):
        attributed = []
        if counter_origins:
            for name, count in card.counters.items():
                p, q = (power_toughness_counter_modifier({name: 1}, stat) for stat in ("power", "toughness"))
                if not (p or q):
                    continue
                rows = counter_origins(card, name, count)
                if not rows:
                    attributed.clear()
                    break
                attributed.extend(dict(row, operation="counters", counter=name, p=p, q=q) for row in rows)
        reasons.extend(attributed or [{"operation": "counters", "p": counter_delta[0], "q": counter_delta[1]}])
    duration = card.annotations.get("until_end_of_turn") or {}
    if any(duration.get(stat, 0) for stat in ("power", "toughness")):
        reasons.append({"operation": "modify_power_toughness", "duration": "until_end_of_turn",
                        "p": duration.get("power", 0), "q": duration.get("toughness", 0)})
    if reasons or tuple(str(value) for value in base) != (str(obj["p"]), str(obj["q"])):
        changes["stats"] = {"base": list(base), "reasons": reasons}
    return changes


def _project_permanent_designations(obj, card, *, visible, cards, is_public):
    if card.zone == "battlefield":
        if card.phased_out:
            obj["phased_out"] = True
        if visible and not card.face_down and is_public(card):
            from .entry_designations import KHANS_DRAGONS_FACTIONS
            from .linked_ability_exile_state import public_linked_exile_refs

            faction = card.annotations.get("chosen_faction")
            if not card.phased_out and faction in KHANS_DRAGONS_FACTIONS:
                obj["chosen_faction"] = faction
            chosen_name = card.annotations.get("chosen_name")
            if isinstance(chosen_name, str) and chosen_name.strip() and not card.phased_out:
                obj["chosen_name"] = chosen_name
            links = list(public_linked_exile_refs(card, cards, is_public))
            if CONDITIONAL_EXILE_BINDINGS in card.annotations:
                links.extend(
                    linked.ref for binding in source_conditional_bindings(card)
                    for linked in conditional_return_objects(binding, cards)
                    if is_public(linked)
                )
            if links:
                obj["linked_exile"] = list(dict.fromkeys(links))
    if visible and card.zone == "battlefield" and "chosen_number" in card.annotations:
        from .entry_designations import EntryDesignationKind, validate_designation
        obj["chosen_number"] = int(validate_designation(
            EntryDesignationKind.NUMBER_ONE_TO_TEN, card.annotations["chosen_number"],
        ))
    from .permanent_designations import current_solved

    if visible and not card.phased_out and obj.get("stickers"):
        from .rules.name_stickers import printed_markers

        visible_slots = {row["sticker"] for row in obj["stickers"]}
        if markers := printed_markers(card, visible_slots=visible_slots):
            obj["printed_markers"] = markers
    if current_solved(card):
        obj["solved"] = True
    if card.monstrous_value is not None:
        obj["monstrous"] = card.monstrous_value
    if card.suspected_at is not None:
        obj["suspected"] = True
    if card.renowned:
        obj["renowned"] = True
    if card.harnessed:
        obj["harnessed"] = True
    from .saddle import is_saddled
    if is_saddled(card):
        obj["saddled"] = True


class CardInspectionProjection:
    """Read-only, visibility-scoped inspection data for the current projection."""

    def _marked_damage_sources(self, card: CardInstance) -> list[dict[str, Any]]:
        """Only explain marks reconciled to this public incarnation this turn."""
        remaining = card.marked_damage
        rows = []
        for event in reversed(self.state.events[-512:]):
            if event.turn_sequence != self.state.turn_sequence or remaining <= 0:
                break
            if event.code not in {"combat.damage", "effect.damage", "effect.damage.fixed_set"}:
                continue
            if not self._event_visible(event, "spectator"):
                continue
            hits = event.details.get("damage_events") or (event.details.get("damage_event"),)
            for hit in hits:
                if (not isinstance(hit, Mapping) or hit.get("target_kind") != "permanent"
                        or hit.get("target_logical_object_id") != card.logical_object_id
                        or hit.get("target_object_id") != card.object_id):
                    continue
                amount = hit.get("amount")
                if type(amount) is not int or amount <= 0:
                    continue
                if amount > remaining or hit.get("source_controller") not in self.state.players:
                    return []
                row = {"operation": "damage", "amount": amount, "seat": hit["source_controller"],
                       "combat": bool(hit.get("combat"))}
                source = self.state.cards.get(hit.get("source_object_id"))
                if (source and source.ref == hit.get("source") and source.zone in {"battlefield", "graveyard", "exile", "command"}
                        and hit.get("source_zone") in {"battlefield", "stack"}):
                    row.update(self._inspection_source(source.object_id))
                rows.append(row)
                remaining -= amount
        return rows[::-1] if remaining == 0 else []

    def _counter_origins(self, card: CardInstance, name: str, count: int) -> list[dict[str, Any]]:
        # Reconcile only a contiguous public placement history for this incarnation.
        # After a removal we cannot say which indistinguishable counters survived.
        remaining = count
        rows = []
        moved = set()
        for event in reversed(self.state.events[-512:]):
            if event.code == "zone.move":
                moved.update(event.changed_objects)
                if card.object_id in moved or event.details.get("object") == card.ref:
                    break
            if event.code == "replacement.apply":
                data = event.details
                if (data.get("object") == card.ref and data.get("source") == card.ref
                        and data.get("destination") == "battlefield"
                        and self._event_visible(event, "spectator")):
                    entries = [entry for entry in data.get("counters") or ()
                               if isinstance(entry, Mapping) and entry.get("name") == name]
                    if len(entries) == 1 and entries[0].get("amount") == remaining:
                        rows.append({**self._inspection_source(card.object_id), "count": remaining,
                                     "origin": "entry"})
                        return rows[::-1]
            if event.code != "counter.add":
                continue
            data = event.details
            if data.get("object") != card.ref or data.get("counter") != name:
                continue
            if not self._event_visible(event, "spectator"):
                break
            amount = data.get("placed")
            if amount == 0:
                continue
            if (type(amount) is not int or not 0 < amount <= remaining or data.get("after") != remaining
                    or data.get("before") != remaining - amount):
                break
            ref = data.get("source")
            source = self._event_public_source(ref) if isinstance(ref, str) and ref else None
            if source is None or source.object_id in moved:
                break
            identity = self._inspection_source(source.object_id)
            if not identity:
                break
            if event.actor in self.state.players:
                identity["seat"] = event.actor
            rows.append({**identity, "count": amount})
            remaining -= amount
            if not remaining:
                return rows[::-1]
        return []

    def _inspection_source(self, source_id: str) -> dict[str, str]:
        source = self.state.cards.get(source_id)
        if source is not None and not source.face_down and self._event_card_public(source):
            return {"source": self._effective(source)["n"], "source_ref": source.ref}
        return {}

    def _add_printed_sides(self, obj, card, principal):
        """Physical inspection is independent of the current characteristic face."""
        if card.permanent_composition is not None:
            # Visibility belongs to the carrier. Detached snapshots may still
            # remember a public stack zone even while the carrier is hidden.
            storage = card.permanent_composition
            if not self._card_visible(card, principal) or not _inspectable_merge(card):
                return
            if card.face_down:
                # Only a live carrier can confer private inspection. The
                # projector checks controller and delegated seat visibility.
                state = getattr(self, "state", None)
                if (state is None or state.cards.get(card.object_id) is not card
                        or card.zone != "battlefield" or card.annotations.get("hidden_after_owner_left")):
                    return
            sides = []
            for part, component in zip(storage.parts, storage.topology.components, strict=True):
                row = {}
                if not component.is_token:
                    physical = part.detached_card()
                    if physical.object_kind == "card" and not physical.annotations.get("hidden_after_owner_left"):
                        CardInspectionProjection._printed_record(self, row, physical)
                sides.append(row)
            if any(sides):
                obj["component_printed_sides"] = sides
            return
        if card.is_token or card.object_kind != "card" or not self._card_visible(card, principal):
            return
        CardInspectionProjection._printed_record(self, obj, card)

    def _printed_record(self, obj, card):
        from .carddb import PhysicalLayout

        try:
            record = self.card_db.by_oracle_id(card.oracle_id)
        except KeyError:
            return
        if record is None or record.oracle_id != card.oracle_id:
            return
        layout = PhysicalLayout.read(record.layout)
        if layout.double_faced and len(record.faces) == 2:
            keys = ("name", "mana_cost", "type_line", "oracle_text", "power", "toughness", "loyalty", "defense")
            sides = [{key: face[key] for key in keys if isinstance(face.get(key), str)}
                     for face in record.faces]
            if all(side.get("name") and side.get("type_line") for side in sides):
                obj["printed_sides"] = sides
        elif layout is PhysicalLayout.MELD and card.printing is not None and len(card.printing.faces) == 2:
            # Refer only to this printing. Never follow all_parts to a partner or result.
            obj["printed_side_indices"] = [0, 1]

    def _add_activation_rows(self, obj, card, principal):
        self._add_printed_sides(obj, card, principal)
        # Private planning hints. Reuse the engine's current catalog, including
        # layer changes and grants. Only an issued offer authorizes a command.
        if (self.activation_inspector is not None and not card.face_down
                and card.zone in {"hand", "battlefield"}
                and self.seat_for(principal) == card.controller):
            obj["incarnation"] = card.zone_change_counter
            if card.zone == "battlefield" and not card.phased_out:
                rows = self.activation_inspector(card)
                if rows:
                    obj["activation_rows"] = rows

    def _public_saddle_payments(self, card: CardInstance) -> int:
        """Count public payments by this payer since its last zone change."""
        from .errors import GameRuleError
        from .saddle import SaddlePayment

        count = 0
        for event in reversed(self.state.events):
            if event.turn_sequence != self.state.turn_sequence:
                break
            if event.code not in {"zone.move", "cost.saddle"}:
                continue
            if not isinstance(event.changed_objects, (list, tuple)):
                return 0
            if card.object_id not in event.changed_objects:
                continue
            if event.code == "zone.move":
                break
            if not self._event_visible(event, "spectator"):
                continue
            try:
                payments = SaddlePayment.from_event(event)
            except GameRuleError:
                return 0
            # commit_crew_cost writes changed_objects in the same order as refs.
            payment = payments[event.changed_objects.index(card.object_id)]
            if payment.payer_ref != card.ref or payment.actor not in self.state.players:
                return 0
            count += 1
        return count

    def _external_public_source(self, source_id: str) -> dict[str, str]:
        info = self._inspection_source(source_id)
        if not info:
            return {}
        source = self.state.cards.get(source_id)
        if source is not None and (wire_zone := _PUBLIC_ZONE_WIRE.get(source.zone)):
            seat = source.controller if source.zone == "battlefield" else source.owner
            if seat in self.state.players:
                info["source_seat"] = seat
                info["source_zone"] = wire_zone
        return info

    def _external_rule_changes(
        self, card: CardInstance, effective: Mapping[str, Any],
    ) -> list[dict[str, Any]]:
        """Collect active external restrictions, requirements, taxes, and preventions affecting card."""
        if card.zone != "battlefield" or card.face_down or card.phased_out:
            return []
        from .continuous_effect_model import ContinuousObjectIdentity

        identity = ContinuousObjectIdentity(
            object_id=card.object_id, logical_object_id=card.logical_object_id,
        )
        is_creature = _is_type(effective, "creature")
        collected: list[dict[str, Any]] = []
        seen: set[tuple[Any, ...]] = set()
        attached_goad_seats: set[str] = set()

        def emit(row: dict[str, Any]) -> None:
            key = (
                row.get("operation"), row.get("value"),
                row.get("source_ref"), row.get("seat"), row.get("duration"),
            )
            if key not in seen:
                seen.add(key)
                collected.append(row)

        self._collect_continuous_external_rules(card, effective, identity, is_creature, emit)
        self._collect_static_external_rules(
            card, effective, is_creature, attached_goad_seats, collected, emit,
        )
        self._collect_goad_designation_rules(card, attached_goad_seats, emit)
        self._collect_prevention_external_rules(card, is_creature, emit)
        return collected

    def _collect_continuous_external_rules(
        self,
        card: CardInstance,
        effective: Mapping[str, Any],
        identity: Any,
        is_creature: bool,
        emit: Callable[[dict[str, Any]], None],
    ) -> None:
        from .control_effects import controlled_declaration_source_is_current
        from .damage_prevention_permission import ResolvedDamagePreventionProhibition
        from .declaration_rule_effects import (
            ResolutionDeclarationRuleEffect, ResolvedActivationProhibition,
        )
        from .sacrifice_prohibition_model import ResolvedSacrificeProhibition
        from .source_untap_rule_model import ResolvedSourceUntapRestraint

        state = self.state
        public_source = self._external_public_source
        for effect in getattr(state, "continuous_effects", None) or ():
            if isinstance(effect, ResolutionDeclarationRuleEffect):
                if not controlled_declaration_source_is_current(state, effect.controlled_source):
                    continue
                applies = identity in effect.locked_objects or (
                    effect.live_query is not None
                    and _matches_basic_object_query(card, effective, effect.live_query)
                )
                if not applies:
                    continue
                for row in _declaration_rule_rows(
                    effect.restriction,
                    duration=effect.duration.value,
                    origin="resolution",
                    public_source=public_source,
                    source_id=effect.source_id,
                    expires_on_next_turn_of=effect.expires_on_next_turn_of,
                    block_opponents_of=effect.block_opponents_of,
                    forbid_activations=effect.forbid_activations,
                ):
                    emit(row)
            elif isinstance(effect, ResolvedSourceUntapRestraint):
                if identity in effect.locked_objects:
                    emit(_external_rule_row(
                        "restriction", "Doesn't untap",
                        duration=effect.duration.value, origin="resolution",
                        public_source=public_source, source_id=effect.source_id,
                        category="untap", match="doesn't untap",
                    ))
            elif isinstance(effect, ResolvedSacrificeProhibition):
                if effect.subject == identity:
                    emit(_external_rule_row(
                        "restriction", "Can't be sacrificed",
                        duration=effect.duration.value, origin="resolution",
                        public_source=public_source, source_id=effect.source_id,
                        category="sacrifice", match="can't be sacrificed",
                    ))
            elif isinstance(effect, ResolvedActivationProhibition):
                if effect.subject == identity:
                    emit(_external_rule_row(
                        "restriction", "Can't activate abilities",
                        duration=effect.duration.value, origin="resolution",
                        public_source=public_source, source_id=effect.source_id,
                        category="activation", match="can't be activated",
                    ))
            elif isinstance(effect, ResolvedDamagePreventionProhibition):
                emit(_external_rule_row(
                    "restriction", "Damage can't be prevented",
                    duration=effect.duration.value, origin="resolution",
                    public_source=public_source, source_id=effect.source_id,
                    category="damage", match="can't be prevented",
                ))
            else:
                self._collect_continuous_combat_rule(effect, card, identity, is_creature, emit)

    def _collect_continuous_combat_rule(
        self,
        effect: Any,
        card: CardInstance,
        identity: Any,
        is_creature: bool,
        emit: Callable[[dict[str, Any]], None],
    ) -> None:
        from .block_capacity_rule_model import ResolvedBlockCapacityRule
        from .chosen_attack_turn_model import ResolvedChosenAttackTurn
        from .counter_bound_attack_model import ResolvedCounterBoundAttackRestriction
        from .next_turn_attack_restriction_model import ResolvedNextTurnAttackRestriction
        from .protected_attack_payment_model import ResolvedProtectedAttackPayment
        from .source_block_pair_model import ResolvedSourceBlockPair

        state = self.state
        public_source = self._external_public_source
        if isinstance(effect, ResolvedBlockCapacityRule):
            if effect.subject == identity and effect.require_each_attacker:
                emit(_external_rule_row(
                    "requirement", "Must block each attacking creature if able",
                    duration=effect.duration.value, origin="resolution",
                    public_source=public_source, source_id=effect.source_id,
                    category="combat", match="blocks each",
                ))
        elif isinstance(effect, ResolvedSourceBlockPair):
            if effect.blocker == identity and effect.required:
                emit(_external_rule_row(
                    "requirement", "Must block designated attacker if able",
                    duration=effect.duration.value, origin="resolution",
                    public_source=public_source, source_id=effect.source_id,
                    category="combat", match="block",
                ))
        elif isinstance(effect, ResolvedNextTurnAttackRestriction):
            if is_creature and effect.applies(state, card.controller):
                emit(_external_rule_row(
                    "restriction", f"Can't attack {effect.protected_player}",
                    duration=effect.duration.value, origin="resolution",
                    public_source=public_source, source_id=effect.source_id,
                    category="combat", match="can't attack", seat=effect.protected_player,
                ))
        elif isinstance(effect, ResolvedCounterBoundAttackRestriction):
            if effect.applies(card):
                emit(_external_rule_row(
                    "restriction", f"Can't attack {effect.protected_player}",
                    duration=effect.duration.value, origin="resolution",
                    public_source=public_source, source_id=effect.source_id,
                    category="combat", match="can't attack", seat=effect.protected_player,
                ))
        elif isinstance(effect, ResolvedChosenAttackTurn):
            if identity in effect.turn.selected and effect.turn.is_current(state, card.controller):
                emit(_external_rule_row(
                    "requirement", "Must attack if able",
                    duration="until_end_of_turn", origin="resolution",
                    public_source=public_source, source_id=effect.source_id,
                    category="combat", match="attack",
                ))
        elif isinstance(effect, ResolvedProtectedAttackPayment):
            if is_creature and card.controller != effect.expires_on_next_turn_of:
                target = (
                    f"{effect.expires_on_next_turn_of} or their planeswalkers"
                    if effect.cost.includes_planeswalkers else effect.expires_on_next_turn_of
                )
                emit(_external_rule_row(
                    "tax", f"Pay {effect.cost.printed_cost} to attack {target}",
                    duration=effect.duration.value, origin="resolution",
                    public_source=public_source, source_id=effect.source_id,
                    category="combat", match="unless", seat=effect.expires_on_next_turn_of,
                ))

    def _collect_static_external_rules(
        self,
        card: CardInstance,
        effective: Mapping[str, Any],
        is_creature: bool,
        attached_goad_seats: set[str],
        collected: list[dict[str, Any]],
        emit: Callable[[dict[str, Any]], None],
    ) -> None:
        state = self.state
        public_source = self._external_public_source
        for source in sorted(state.cards.values(), key=lambda c: c.ref):
            if source.zone != "battlefield" or source.phased_out or source.face_down:
                continue
            # Strictly check public visibility before reading any source characteristics!
            if not public_source(source.object_id):
                continue
            source_effective = self._effective(source)
            fragments = source_effective.get("_ability_fragments") or ()
            from_fragments_before = len(collected)
            is_attached = source.attached_to == card.object_id
            for fragment in fragments:
                self._collect_static_fragment_rule(
                    card, effective, source, source_effective, fragment,
                    is_creature, is_attached, attached_goad_seats, emit,
                )
            # Exact-line fallback for uncompiled static battlefield rules (e.g. War's Toll)
            if len(collected) == from_fragments_before and source.object_id != card.object_id:
                for row in _static_fallback_rows(
                    card, effective, source, source_effective, public_source=public_source,
                ):
                    emit(row)

    def _collect_static_fragment_rule(
        self,
        card: CardInstance,
        effective: Mapping[str, Any],
        source: CardInstance,
        source_effective: Mapping[str, Any],
        fragment: Any,
        is_creature: bool,
        is_attached: bool,
        attached_goad_seats: set[str],
        emit: Callable[[dict[str, Any]], None],
    ) -> None:
        from .ability_fragments import ActivationProhibitionSpec
        from .declaration_fragments import AttachedGoadSpec, DeclarationCostTemplate

        public_source = self._external_public_source
        if isinstance(fragment, AttachedGoadSpec):
            if is_attached and is_creature:
                source_type = str(source_effective.get("t") or "").casefold()
                subtypes = set(source_type.split("—", 1)[-1].split()) if "—" in source_type else set()
                if fragment.source_subtype.casefold() in subtypes:
                    attached_goad_seats.add(source.controller)
                    emit(_external_rule_row(
                        "requirement",
                        f"Goaded — must attack a player other than {source.controller} if able",
                        duration="while_source_present", origin="attachment",
                        public_source=public_source, source_id=source.object_id,
                        category="goad", match="goad", seat=source.controller,
                    ))
        elif isinstance(fragment, ActivationProhibitionSpec):
            if fragment.relation == "attached" and is_attached:
                text = (
                    "Can't activate nonmana abilities"
                    if fragment.scope == "nonmana" else "Can't activate abilities"
                )
                emit(_external_rule_row(
                    "restriction", text,
                    duration="while_source_present", origin="attachment",
                    public_source=public_source, source_id=source.object_id,
                    category="activation", match="can't be activated",
                ))
        elif isinstance(fragment, DeclarationCostTemplate):
            if not is_creature or card.controller == source.controller:
                return
            if "attack" in fragment.declarations and fragment.scope == "source_controller":
                target = (
                    f"{source.controller} or their planeswalkers"
                    if fragment.includes_planeswalkers else source.controller
                )
                cost_text = fragment.printed_cost.upper()
                emit(_external_rule_row(
                    "tax", f"Pay {cost_text} to attack {target}",
                    duration="while_source_present", origin="static_ability",
                    public_source=public_source, source_id=source.object_id,
                    category="combat", match="unless their controller pays",
                    seat=source.controller,
                ))
            if "block" in fragment.declarations:
                cost_text = fragment.printed_cost.upper()
                emit(_external_rule_row(
                    "tax", f"Pay {cost_text} to block",
                    duration="while_source_present", origin="static_ability",
                    public_source=public_source, source_id=source.object_id,
                    category="combat", match="block",
                    seat=source.controller,
                ))
        elif type(fragment).__name__ == "EnchantedPlayerAttackRequirementSpec":
            if is_creature and source.attached_player == card.controller:
                emit(_external_rule_row(
                    "requirement", "Must attack if able",
                    duration="while_source_present", origin="attachment",
                    public_source=public_source, source_id=source.object_id,
                    category="combat", match="attack",
                ))
        else:
            self._collect_static_declaration_rule(
                card, effective, source, fragment, is_attached, emit,
            )

    def _collect_static_declaration_rule(
        self,
        card: CardInstance,
        effective: Mapping[str, Any],
        source: CardInstance,
        fragment: Any,
        is_attached: bool,
        emit: Callable[[dict[str, Any]], None],
    ) -> None:
        from .bound_declaration_model import BoundStaticDeclarationRulesSpec
        from .declaration_fragments import (
            DeclarationRequirementTemplate, DeclarationRestrictionTemplate,
        )

        public_source = self._external_public_source
        if isinstance(fragment, DeclarationRestrictionTemplate):
            if source.object_id == card.object_id and fragment.scope == "self":
                return
            applies = (
                (fragment.scope == "attached" and is_attached)
                or (fragment.scope == "source_opponents" and card.controller != source.controller)
                or (fragment.scope == "global" and source.object_id != card.object_id)
            )
            if not applies or not _matches_declaration_predicate(card, effective, fragment.subject):
                return
            for row in _declaration_rule_rows(
                fragment,
                duration="while_source_present",
                origin="attachment" if fragment.scope == "attached" else "static_ability",
                public_source=public_source,
                source_id=source.object_id,
            ):
                emit(row)
        elif isinstance(fragment, DeclarationRequirementTemplate):
            if source.object_id == card.object_id and fragment.scope == "self":
                return
            if fragment.scope == "attached" and is_attached:
                for row in _declaration_rule_rows(
                    fragment,
                    duration="while_source_present",
                    origin="attachment",
                    public_source=public_source,
                    source_id=source.object_id,
                ):
                    emit(row)
        elif isinstance(fragment, BoundStaticDeclarationRulesSpec):
            if fragment.source_condition is not None:
                return
            if fragment.scope == "source" and source.object_id == card.object_id:
                return
            if fragment.scope == "attached" and not is_attached:
                return
            if fragment.exclude_source and source.object_id == card.object_id:
                return
            if fragment.controller == "source_controller" and card.controller != source.controller:
                return
            if fragment.controller == "source_owner" and card.owner != source.controller:
                return
            if fragment.controller == "source_opponents" and card.controller == source.controller:
                return
            if not _matches_basic_object_query(card, effective, fragment.query):
                return
            for rule in fragment.rules:
                for row in _declaration_rule_rows(
                    rule,
                    duration="while_source_present",
                    origin="attachment" if fragment.scope == "attached" else "static_ability",
                    public_source=public_source,
                    source_id=source.object_id,
                ):
                    emit(row)

    def _collect_goad_designation_rules(
        self,
        card: CardInstance,
        attached_goad_seats: set[str],
        emit: Callable[[dict[str, Any]], None],
    ) -> None:
        resolver = getattr(self, "goading_players_resolver", None)
        goaders = (
            resolver(card)
            if resolver is not None and card.attachments
            else tuple(designation.player for designation in (card.goaded_by or ()))
        )
        for goader in goaders:
            if goader in attached_goad_seats:
                continue
            emit(_external_rule_row(
                "requirement",
                f"Goaded — must attack a player other than {goader} if able",
                duration="until_next_turn", origin="designation",
                public_source=self._external_public_source, category="goad", seat=goader,
            ))

    def _collect_prevention_external_rules(
        self,
        card: CardInstance,
        is_creature: bool,
        emit: Callable[[dict[str, Any]], None],
    ) -> None:
        from .damage_modifier_state import PreventionDamageKind, PreventionMode

        state = self.state
        public_source = self._external_public_source
        for shield in getattr(state, "damage_prevention_shields", None) or ():
            subject = shield.subject
            matches_card = (
                subject.kind == "permanent"
                and subject.object_id == card.object_id
                and subject.logical_object_id == card.logical_object_id
            )
            matches_global_combat = (
                subject.kind == "any"
                and shield.damage_kind is PreventionDamageKind.COMBAT
                and is_creature
            )
            if not (matches_card or matches_global_combat):
                continue
            kind = "combat damage" if shield.damage_kind is PreventionDamageKind.COMBAT else "damage"
            if shield.mode is PreventionMode.ALL:
                text = f"Prevent all {kind}"
            elif shield.mode is PreventionMode.AMOUNT and shield.remaining is not None:
                text = f"Prevent the next {shield.remaining} {kind}"
            else:
                text = f"Prevent the next {kind}"
            emit(_external_rule_row(
                "prevention", text,
                duration=shield.duration.value, origin="prevention",
                public_source=public_source, source_id=shield.source_id,
                category="damage", match="prevent",
            ))
        for redir in getattr(state, "damage_redirections", None) or ():
            subject = redir.subject
            if (subject.kind == "permanent"
                    and subject.object_id == card.object_id
                    and subject.logical_object_id == card.logical_object_id):
                text = "Next 1 damage redirected" if redir.maximum_damage == 1 else "Damage redirected"
                emit(_external_rule_row(
                    "prevention", text,
                    duration=redir.duration.value, origin="prevention",
                    public_source=public_source, source_id=redir.source_id,
                    category="redirection", match="redirect",
                ))

    def _add_battlefield_details(self, obj, card, effective):
        if not card.phased_out and (count := self._public_saddle_payments(card)):
            obj["saddle_payments_this_turn"] = count
        characteristics = {
            "type_line": effective["t"],
            "power": effective["p"],
            "toughness": effective["q"],
        }
        temporary_pt: dict[str, int] = {}
        layered_temporary = effective.get("temporary_pt", {})
        legacy_temporary = card.annotations.get("until_end_of_turn") or {}
        for key, stat in (("p", "power"), ("q", "toughness")):
            current = exact_numeric_characteristic(card, characteristics, stat)
            if current is None:
                continue
            obj[key] = current
            adjustment = 0 if f"continuous_{stat}" in card.annotations else layered_temporary.get(key, 0)
            if adjustment is not None:
                delta = adjustment + int(legacy_temporary.get(stat, 0))
                if delta and not card.phased_out:
                    temporary_pt[key] = delta
        if temporary_pt:
            obj["temp_pt"] = temporary_pt
        # The control timestamp stays private. Publish only the
        # current restriction, after all effective haste grants.
        if (not card.phased_out and self.summoning_sickness_resolver is not None
                and self.summoning_sickness_resolver(card)):
            obj["summoning_sick"] = 1
        if not card.phased_out and (display := build_card_inspection(
            card, effective, obj, self._inspection_source, self._counter_origins,
            external_rules=lambda: self._external_rule_changes(card, effective),
        )):
            obj["display_v1"] = display
