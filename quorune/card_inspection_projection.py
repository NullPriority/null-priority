"""Read-only fields for an authorized card inspector."""

from __future__ import annotations

from typing import Any, Callable, Mapping

from .continuous_effect_model import ContinuousEffect, Layer
from .counter_names import power_toughness_counter_modifier
from .model import CardInstance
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


def build_card_inspection(
    card: CardInstance, effective: Mapping[str, Any], obj: Mapping[str, Any],
    public_source_name: Callable[[str], str | None],
) -> dict[str, Any]:
    effects = effective.get("_display_effects", ())
    ability_operations = [op.op for effect in effects if effect.layer is Layer.ABILITY for op in effect.operations]
    current = effective["o"]
    printed = effective.get("_printed_rules", current)
    changes: dict[str, Any] = {}
    if ability_operations or effective["k"] != effective.get("_printed_keywords", effective["k"]):
        changes["keywords"] = list(effective["k"])
    if (ability_operations and ability_operations[-1] == "remove_all_abilities"
            and not effective["k"] and not effective.get("_current_non_keyword_abilities")):
        changes.update(text_mode="override", text="")
    elif any(op not in {"add_ability", "add_rules_text"} for op in ability_operations):
        changes["text_mode"] = "unavailable"
    elif current != printed:
        changes.update(text_mode="override", text=current)
    if (card.is_token and current and "text_mode" not in changes
            and current.replace("\n", " / ") != obj.get("o")):
        changes.update(text_mode="override", text=current)
    if "p" not in obj or "q" not in obj:
        return changes

    base = effective.get("_printed_stats", (None, None))
    reasons = []
    for effect in effects:
        if effect.layer not in {Layer.COPY, Layer.POWER_TOUGHNESS}:
            continue
        name = public_source_name(effect.source_id)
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
            if name is not None:
                row["source"] = name
            reasons.append(row)
    counter_delta = [power_toughness_counter_modifier(card.counters, stat) for stat in ("power", "toughness")]
    if any(counter_delta):
        reasons.append({"operation": "counters", "p": counter_delta[0], "q": counter_delta[1]})
    duration = card.annotations.get("until_end_of_turn") or {}
    if any(duration.get(stat, 0) for stat in ("power", "toughness")):
        reasons.append({"operation": "modify_power_toughness", "duration": "until_end_of_turn",
                        "p": duration.get("power", 0), "q": duration.get("toughness", 0)})
    if reasons or tuple(str(value) for value in base) != (str(obj["p"]), str(obj["q"])):
        changes["stats"] = {"base": list(base), "reasons": reasons}
    return changes
