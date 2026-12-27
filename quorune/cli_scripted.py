from __future__ import annotations

from pathlib import Path
from typing import Any

from .pilot import (
    ManualJsonPilot,
    PilotMemory,
    ScriptedPilot,
    SubprocessJsonPilot,
)


def _scripted_rules_order_choice(
    kind: str,
    context: dict[str, Any],
    actions: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if kind not in {
        "state.legend",
        "choice.apnap",
        "trigger.order",
        "permanent.timestamp_order",
    }:
        return None
    options = (
        context.get("keep_one")
        or context.get("options")
        or (
            [item["id"] for item in context.get("cards", [])]
            if kind == "permanent.timestamp_order"
            else []
        )
        or [item["id"] for item in context.get("triggers") or []]
    )
    if kind == "state.legend":
        choices: dict[str, Any] = {"card": options[0]}
    elif kind == "trigger.order":
        choices = {"triggers": options}
    elif kind == "permanent.timestamp_order":
        choices = {"cards": options}
    else:
        choices = {"cards": options[: int(context.get("count", 0))]}
    return {
        "action_id": actions[0]["id"] if actions else "choose",
        **choices,
        "plan": "DEVELOP_ENGINE",
        "reason": "Make the deterministic required rules choice.",
    }


def _scripted_cast_option(action: dict[str, Any]) -> dict[str, Any] | None:
    options = list(action.get("cost_options") or [])
    return next(
        (option for option in options if option.get("id") == "normal"), None
    ) or (options[0] if options else None)


def _scripted_cast_payment(option: dict[str, Any]) -> dict[str, Any]:
    schema = dict(option.get("choice_schema") or {})
    choices: dict[str, Any] = {"cost_option": option["id"]}
    if schema.get("exile_card", {}).get("legal_refs"):
        choices["exile_card"] = schema["exile_card"]["legal_refs"][0]
    if schema.get("exile_cards", {}).get("legal_refs"):
        selector = schema["exile_cards"]
        choices["exile_cards"] = list(selector["legal_refs"])[
            : int(selector["count"])
        ]
    if schema.get("x"):
        choices["x"] = int(schema["x"].get("minimum", 0))
    return choices


def _scripted_target_groups(
    target_schema: dict[str, Any],
) -> tuple[list[str], list[dict[str, Any]]]:
    if 0 in target_schema.get("legal_mode_counts", ()):
        return [], []
    legal_modes = list(target_schema.get("legal_modes") or [])
    if legal_modes:
        mode = legal_modes[0]
        groups = list(
            target_schema.get("mode_schemas", {})
            .get(mode, {})
            .get("groups", [])
        )
        return [mode], groups
    return [], list(target_schema.get("groups") or [])


def _scripted_search_choice(context: dict[str, Any]) -> dict[str, Any]:
    choices = list(context.get("search_cards") or [])
    selected = choices[0]["id"] if choices else None
    maximum = int(
        context.get("search_spec", {}).get("count", {}).get("maximum", 1)
    )
    return {
        "action_id": "choose",
        **(
            {"search_card": selected}
            if maximum == 1
            else {"search_cards": [item["id"] for item in choices[:maximum]]}
        ),
        "entry_pay_life": False,
        "plan": "FIX_COLORS",
        "reason": "Choose a legal typed source and preserve life unless untapped mana is required.",
    }


def _scripted_semantic_choice(
    kind: str,
    context: dict[str, Any],
) -> dict[str, Any]:
    options = list(
        context.get("options")
        or context.get("target_schema", {}).get("legal_refs")
        or []
    )
    choices: dict[str, Any] = {}
    if kind == "semantic.target":
        schema = dict(context.get("target_schema") or {})
        modes, groups = _scripted_target_groups(schema)
        if modes or "legal_mode_counts" in schema:
            choices["modes"] = modes
        choices["targets"] = [
            ref
            for group in groups
            for ref in list(group.get("legal_refs") or [])[
                : int(group.get("min", 0))
            ]
        ]
    elif context.get("operation") == "choose_mana":
        choices["choice"] = "G"
    elif context.get("operation") == "choose_card_name":
        choices["card_name"] = "Sensei's Divining Top"
    elif context.get("operation") in {
        "counter_unless_pay",
        "ward_counter_unless_pay",
        "pay_or_lose",
    }:
        choices["pay"] = False
    elif context.get("operation") == "proliferate":
        choices["objects"] = options
    elif options:
        choices["card"] = options[0]
    return {
        "action_id": "choose",
        **choices,
        "plan": "DEVELOP_ENGINE",
        "reason": "Make the advertised semantic choice that advances the current engine line.",
    }


def _scripted_useful_cast(item: dict[str, Any]) -> bool:
    option = _scripted_cast_option(item)
    if option is None:
        return True
    schema = dict(
        option.get("target_schema") or item.get("target_schema") or {}
    )
    groups = list(schema.get("groups") or [])
    if (
        (
            option.get("kind") == "alternate_exile"
            or any(
                key in option.get("choice_schema", {})
                for key in ("exile_card", "exile_cards")
            )
        )
        and groups
        and all(int(group.get("min", 0)) == 0 for group in groups)
        and not any(group.get("legal_refs") for group in groups)
    ):
        return False
    return True


def _scripted_cast_choice(cast: dict[str, Any]) -> dict[str, Any]:
    selected_cost = _scripted_cast_option(cast)
    choices = (
        _scripted_cast_payment(selected_cost)
        if selected_cost is not None
        else {}
    )
    target_schema = dict(
        (selected_cost or {}).get("target_schema")
        or cast.get("target_schema")
        or {}
    )
    if target_schema:
        modes, groups = _scripted_target_groups(target_schema)
        if modes:
            choices["modes"] = modes
        has_exile = any(
            key in choices for key in ("exile_card", "exile_cards")
        )
        choices["targets"] = [
            ref
            for group in groups
            for ref in list(group.get("legal_refs") or [])[
                : max(
                    int(group.get("min", 0)),
                    min(1, int(group.get("max", 1))) if has_exile else 0,
                )
            ]
        ]
    return {
        "action_id": cast["id"],
        **choices,
        "plan": "DEVELOP_ENGINE",
        "reason": "Deploy an affordable engine piece from the complete legal-action catalog.",
    }


def _scripted_action_choice(
    actions: list[dict[str, Any]],
) -> dict[str, Any]:
    land = next(
        (item for item in actions if item.get("kind") == "play_land"), None
    )
    if land:
        choices: dict[str, Any] = {}
        if land.get("choice_schema", {}).get("pay_life"):
            choices["pay_life"] = False
        return {
            "action_id": land["id"],
            **choices,
            "plan": "DEVELOP_MANA",
            "reason": "Make the available land drop and preserve life unless tempo requires otherwise.",
        }
    cast = next(
        (
            item
            for item in actions
            if item.get("kind") == "cast" and _scripted_useful_cast(item)
        ),
        None,
    )
    if cast:
        return _scripted_cast_choice(cast)
    fetch = next(
        (
            item
            for item in actions
            if item.get("kind") == "activate"
            and item.get("choice_schema", {}).get("resolution_time")
        ),
        None,
    )
    if fetch:
        return {
            "action_id": fetch["id"],
            "plan": "FIX_COLORS",
            "reason": "Use the fetchland while its resolution-time typed-land search is available.",
        }
    return {
        "action_id": "pass",
        "yield": "until_public_change",
        "plan": "PASS_WITH_YIELD",
        "reason": "No meaningful development or interaction is currently advertised.",
    }


def _scripted_fixed_decision(
    kind: str,
    context: dict[str, Any],
    actions: list[dict[str, Any]],
) -> dict[str, Any] | None:
    if kind == "mulligan.declare":
        return {
            "action_id": "keep",
            "plan": "MULLIGAN",
            "reason": "Keep a functional hand without chasing an ideal synergy hand.",
        }
    if kind == "mulligan.bottom":
        hand = list(context.get("hand") or [])
        count = int(context.get("count", 0))
        return {
            "action_id": "bottom",
            "cards": [item["id"] for item in hand[:count]],
            "plan": "MULLIGAN",
            "reason": "Bottom the least immediately useful cards after the counted redraw.",
        }
    if kind == "arbiter.resolve":
        return {
            "action_id": "resolve",
            "effects": [],
            "note": "Explicit one-shot provisional resolution; semantic remains unresolved.",
            "plan": "RECOVER",
            "reason": "Resolve once without registering unsupported text or inventing hidden choices.",
        }
    if kind == "combat.attackers":
        return {
            "action_id": "attack",
            "attackers": {},
            "plan": "DEVELOP_ENGINE",
            "reason": "Avoid unsupported combat risk during deterministic characterization.",
        }
    if kind == "combat.blockers":
        return {
            "action_id": "block",
            "blocks": {},
            "plan": "DEVELOP_ENGINE",
            "reason": "No profitable deterministic block is selected.",
        }
    if kind == "cleanup.discard":
        hand = list(context.get("hand") or [])
        count = int(context.get("count", 0))
        return {
            "action_id": "discard",
            "cards": [item["id"] for item in hand[:count]],
            "plan": "RECOVER",
            "reason": "Discard to the authoritative maximum-hand-size requirement.",
        }
    if kind == "state.commander_zone":
        command = next(
            (item for item in actions if item.get("id") == "command"),
            actions[0] if actions else {"id": "command"},
        )
        return {
            "action_id": command["id"],
            "plan": "DEVELOP_ENGINE",
            "reason": "Return the commander to the command zone.",
        }
    return None


def _scripted_choice(
    observation: dict[str, Any],
    decision: dict[str, Any],
    memory: PilotMemory,
) -> dict[str, Any]:
    """Conservative deterministic pilot for local characterization fixtures."""

    kind = str(decision.get("kind") or "")
    context = dict(decision.get("ctx") or {})
    actions = list(decision.get("legal_actions") or [])
    if kind in {"search.fetch", "semantic.search"}:
        return _scripted_search_choice(context)
    if kind in {"semantic.choice", "semantic.target"}:
        return _scripted_semantic_choice(kind, context)
    fixed = _scripted_fixed_decision(kind, context, actions)
    if fixed is not None:
        return fixed
    ordered_choice = _scripted_rules_order_choice(kind, context, actions)
    if ordered_choice is not None:
        return ordered_choice
    return _scripted_action_choice(actions)


def _provider_from_spec(spec: str, output: Path, seat: str):
    if spec == "scripted":
        return ScriptedPilot(chooser=_scripted_choice)
    if spec == "manual":
        return ManualJsonPilot(
            task_path=output / "manual" / f"{seat}-task.json",
        )
    if spec.startswith("subprocess:"):
        return SubprocessJsonPilot(spec.split(":", 1)[1])
    raise ValueError(f"Unknown pilot provider {spec!r}")
