"""Read-only fields for an authorized card inspector."""

from __future__ import annotations

from typing import Any, Callable, Mapping

from .continuous_effect_model import ContinuousEffect, Layer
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
    display["_current_non_keyword_abilities"] = bool(evaluated.get("activated_abilities") or evaluated.get("ability_fragments"))


def _public_components(card: CardInstance) -> list[dict[str, Any]]:
    """Only current, face-up copiable characteristics. Never serialize physical snapshots."""
    storage = card.permanent_composition
    if (not storage or not storage.merges or storage.melded_face or card.face_down or card.phased_out
            or any(part.card_state.get("face_down") for part in storage.parts)):
        return []
    return [
        {"n": values.get("name", ""), "o": values.get("oracle_text", ""),
         "k": list(values.get("keywords") or ()), "m": values.get("mana_cost", ""),
         "t": values.get("type_line", "")}
        for part in storage.parts for values in (part.copiable_values,)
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


def build_card_inspection(
    card: CardInstance, effective: Mapping[str, Any], obj: Mapping[str, Any],
    public_source: Callable[[str], dict[str, str]],
    counter_origins: Callable[[CardInstance, str, int], list[dict[str, Any]]] | None = None,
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
    if effects and (rows := _rule_changes(
        card, effects, public_source, current, {k.casefold() for k in effective["k"]},
        {k.casefold() for k in effective.get("_printed_keywords", ())},
    )):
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
