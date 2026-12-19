"""Unbound Flourishing: X-doubling on permanent spells with {X} and copying {X} instants/sorceries/activated abilities."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError

UNBOUND_NAME = "Unbound Flourishing"
UNBOUND_DOUBLE_LINE = (
    "Whenever you cast a permanent spell with a mana cost that contains {X}, double the value of X."
)
UNBOUND_COPY_LINE = (
    "Whenever you cast an instant or sorcery spell or activate an ability, "
    "if that spell's mana cost or that ability's activation cost contains {X}, "
    "copy that spell or ability. You may choose new targets for the copy."
)

CAPABILITY_DOUBLE_X = "trigger.spell_cast.double_x_value_permanent"
CAPABILITY_COPY_X = "trigger.stack.copy_x_spell_or_activated_ability"
MECHANIC = "unbound-flourishing-x-scaling"
DOUBLE_X_OPERATION = "unbound_flourishing_double_x"
COPY_X_OPERATION = "unbound_flourishing_copy_x_object"
COPY_X_HANDLER_ID = "semantic_choice.unbound_flourishing_retarget"
DOUBLE_MARKER_FIELD = "unbound_flourishing_double_version"
COPY_MARKER_FIELD = "unbound_flourishing_copy_version"

PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
SPELL_NONPERMANENT_TYPES = frozenset({"instant", "sorcery"})

DEPENDENCIES = (
    CAPABILITY_DOUBLE_X,
    CAPABILITY_COPY_X,
    "trigger.placement.apnap",
    "effect.choice.optional_fixed",
    "stack.copy_spell_or_ability",
)


@dataclass(frozen=True, slots=True)
class UnboundFlourishingCopyPlan:
    controller: str
    source_ref: str
    copied_item_id: str
    copied_kind: str  # "spell" | "activated_ability"
    x_value: int
    existing_targets: tuple[str, ...]
    may_choose_new_targets: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "source_ref": self.source_ref,
            "copied_item_id": self.copied_item_id,
            "copied_kind": self.copied_kind,
            "x_value": self.x_value,
            "existing_targets": list(self.existing_targets),
            "may_choose_new_targets": self.may_choose_new_targets,
        }


def double_x_event_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "is_permanent_spell", "op": "eq", "value": True},
            {"field": "mana_cost_contains_x", "op": "eq", "value": True},
        ]
    }


def copy_x_event_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {
                "any": [
                    {
                        "all": [
                            {"field": "object_kind", "op": "eq", "value": "spell"},
                            {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
                            {"field": "mana_cost_contains_x", "op": "eq", "value": True},
                        ]
                    },
                    {
                        "all": [
                            {"field": "object_kind", "op": "eq", "value": "activated_ability"},
                            {"field": "activation_cost_contains_x", "op": "eq", "value": True},
                        ]
                    },
                ]
            },
        ]
    }


def double_x_effect_spec() -> dict[str, Any]:
    return {
        "op": DOUBLE_X_OPERATION,
        DOUBLE_MARKER_FIELD: 1,
        "factor": 2,
    }


def copy_x_effect_spec() -> dict[str, Any]:
    return {
        "op": COPY_X_OPERATION,
        COPY_MARKER_FIELD: 1,
        "may_choose_new_targets": True,
    }


def mana_cost_contains_x(mana_cost: str | None) -> bool:
    return isinstance(mana_cost, str) and "{X}" in mana_cost.upper()


def activation_cost_contains_x(ability: Any) -> bool:
    """Return True if an activated ability's cost contains {X}."""
    if ability is None:
        return False
    if isinstance(ability, Mapping):
        for key in ("cost_text", "mana_cost", "cost", "oracle_cost"):
            val = ability.get(key)
            if isinstance(val, str) and "{X}" in val.upper():
                return True
        mana_req = ability.get("mana_cost_requirements") or ability.get("requirements")
        if isinstance(mana_req, Mapping) and any(str(k).upper() == "X" for k in mana_req):
            return True
        return bool(ability.get("has_x_cost", False))
    for attr in ("cost_text", "mana_cost", "raw_cost", "oracle_cost"):
        val = getattr(ability, attr, None)
        if isinstance(val, str) and "{X}" in val.upper():
            return True
    mana_cost = getattr(ability, "mana_cost_text", None)
    if isinstance(mana_cost, str) and "{X}" in mana_cost.upper():
        return True
    return bool(getattr(ability, "has_x_cost", False))


def _type_tokens(host: Any, type_line: str) -> set[str]:
    if hasattr(host, "_type_parts"):
        types, _, _ = host._type_parts(type_line)
        return {str(t).casefold() for t in types}
    left = type_line.replace("\u2014", "—").split("—", 1)[0]
    return {tok.casefold() for tok in left.split()}


def is_permanent_spell_type(host: Any, type_line: str) -> bool:
    return bool(_type_tokens(host, type_line) & PERMANENT_TYPES)


def is_instant_or_sorcery_type(host: Any, type_line: str) -> bool:
    return bool(_type_tokens(host, type_line) & SPELL_NONPERMANENT_TYPES)


def doubled_x_value(current_x: int | None, *, copies: int = 1) -> int:
    """Return the doubled X value after `copies` active Unbound Flourishing triggers resolve."""
    if current_x is None:
        return 0
    if type(current_x) is not int or current_x < 0:
        raise GameRuleError("X value must be a nonnegative integer")
    if type(copies) is not int or copies < 0:
        raise GameRuleError("Unbound Flourishing copy count must be a nonnegative integer")
    return current_x * (2 ** copies)


def active_unbound_flourishing_sources(host: Any, seat: str) -> list[Any]:
    """Return active Unbound Flourishing permanents controlled by `seat`."""
    sources: list[Any] = []
    cards = getattr(getattr(host, "state", None), "cards", {})
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "phased_out", False):
            continue
        if getattr(card, "controller", None) != seat:
            continue
        name = ""
        if hasattr(host, "_effective_card_data"):
            data = host._effective_card_data(card)
            name = str(data.get("name") or "") if isinstance(data, Mapping) else ""
        if not name:
            name = str(getattr(card, "name", "") or "")
        if name == UNBOUND_NAME:
            sources.append(card)
    return sources


def unbound_flourishing_spell_event_kind(
    host: Any,
    *,
    type_line: str,
    mana_cost: str | None,
) -> str | None:
    """Classify a cast spell for Unbound Flourishing: 'double_x', 'copy_spell', or None."""
    if not mana_cost_contains_x(mana_cost):
        return None
    if is_permanent_spell_type(host, type_line):
        return "double_x"
    if is_instant_or_sorcery_type(host, type_line):
        return "copy_spell"
    return None


def unbound_flourishing_activation_applies(ability: Any) -> bool:
    """Return True if an activated ability triggers Unbound Flourishing's copy trigger."""
    return activation_cost_contains_x(ability)


def apply_unbound_flourishing_double_x(item: Any, *, copies: int = 1) -> int:
    """Double `item.x_value` in place for each resolving Unbound Flourishing trigger."""
    if copies < 0:
        raise GameRuleError("Unbound Flourishing trigger count must be nonnegative")
    current = getattr(item, "x_value", None)
    if current is None:
        return 0
    doubled = doubled_x_value(int(current), copies=copies)
    item.x_value = doubled
    return doubled


def unbound_flourishing_cast_trigger_descriptors(
    host: Any,
    *,
    spell: Any,
    card: Any,
) -> list[dict[str, Any]]:
    """Build typed trigger descriptors for a cast spell under Unbound Flourishing.

    Intended 1-2 line hook in `quorune/rules/casting/commit.py` inside `_dispatch_cast_events`
    (right after `commander_cast_copy_trigger_items`, around line 1290):
    enqueue trigger stack items built from these descriptors for each active Unbound Flourishing.
    """
    controller = str(getattr(spell, "controller", ""))
    sources = active_unbound_flourishing_sources(host, controller)
    if not sources:
        return []
    if hasattr(host, "_effective_card_data"):
        effective = host._effective_card_data(card)
    else:
        effective = {}
    type_line = str(effective.get("type_line") or getattr(card, "type_line", "") or "")
    mana_cost = str(effective.get("mana_cost") or getattr(card, "mana_cost", "") or "")
    kind = unbound_flourishing_spell_event_kind(host, type_line=type_line, mana_cost=mana_cost)
    if kind is None:
        return []
    x_val = int(getattr(spell, "x_value", None) or 0)
    targets = tuple(str(t) for t in (getattr(spell, "targets", ()) or ()))
    descriptors: list[dict[str, Any]] = []
    for source in sources:
        if kind == "double_x":
            descriptors.append({
                "op": DOUBLE_X_OPERATION,
                DOUBLE_MARKER_FIELD: 1,
                "controller": controller,
                "source_ref": str(getattr(source, "ref", "")),
                "target_item_id": str(getattr(spell, "item_id", getattr(spell, "ref", ""))),
                "x_value": x_val,
                "factor": 2,
            })
        else:
            descriptors.append(
                UnboundFlourishingCopyPlan(
                    controller=controller,
                    source_ref=str(getattr(source, "ref", "")),
                    copied_item_id=str(getattr(spell, "item_id", getattr(spell, "ref", ""))),
                    copied_kind="spell",
                    x_value=x_val,
                    existing_targets=targets,
                    may_choose_new_targets=True,
                ).to_dict()
            )
    return descriptors


def unbound_flourishing_activation_trigger_descriptors(
    host: Any,
    *,
    item: Any,
    ability: Any,
) -> list[dict[str, Any]]:
    """Build typed copy trigger descriptors for an activated ability with {X} in its cost.

    Intended 1-2 line hook in `quorune/rules/activation/commit.py` inside
    `_dispatch_completed_activation_triggers` (after `publish_nonmana_activation_copy_occurrence`,
    around line 1180).
    """
    if not unbound_flourishing_activation_applies(ability):
        return []
    controller = str(getattr(item, "controller", ""))
    sources = active_unbound_flourishing_sources(host, controller)
    if not sources:
        return []
    x_val = int(getattr(item, "x_value", None) or 0)
    targets = tuple(str(t) for t in (getattr(item, "targets", ()) or ()))
    return [
        UnboundFlourishingCopyPlan(
            controller=controller,
            source_ref=str(getattr(source, "ref", "")),
            copied_item_id=str(getattr(item, "item_id", getattr(item, "ref", ""))),
            copied_kind="activated_ability",
            x_value=x_val,
            existing_targets=targets,
            may_choose_new_targets=True,
        ).to_dict()
        for source in sources
    ]


def apply_unbound_flourishing_copy_plan(
    plan: Mapping[str, Any],
    *,
    new_targets: Sequence[str] | None = None,
) -> dict[str, Any]:
    """Produce the resolved copy descriptor, optionally substituting new targets."""
    existing = tuple(str(t) for t in (plan.get("existing_targets") or ()))
    chosen = tuple(str(t) for t in new_targets) if new_targets is not None else existing
    return {
        "op": COPY_X_OPERATION,
        COPY_MARKER_FIELD: 1,
        "controller": plan["controller"],
        "copied_item_id": plan["copied_item_id"],
        "copied_kind": plan["copied_kind"],
        "x_value": int(plan.get("x_value", 0)),
        "targets": list(chosen),
        "is_copy": True,
        "retargeted": chosen != existing,
    }


def _find_stack_item(host: Any, item_id: str) -> Any | None:
    for item in getattr(host.state, "stack", ()):
        if item.stack_id == item_id or item.ref == item_id:
            return item
    return None


def apply_unbound_flourishing_double_x_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = DOUBLE_X_OPERATION,
    reason: str = "Unbound Flourishing double X",
) -> int:
    """Execute ``unbound_flourishing_double_x`` on a live permanent spell on the stack.

    Intended 3-line hook in ``quorune/effect_runtime/objects_stack_and_tokens.py``
    inside ``HANDLERS`` (called by ``execute_intent_plan`` without editing ``engine.py``):
        from ..rules.unbound_flourishing import UNBOUND_FLOURISHING_EFFECT_HANDLERS
        HANDLERS.update(UNBOUND_FLOURISHING_EFFECT_HANDLERS)
    """
    del reason
    if operation != DOUBLE_X_OPERATION:
        raise GameRuleError(f"Unsupported Unbound Flourishing operation {operation!r}")
    declared_controller = effect.get("controller")
    if declared_controller is not None and declared_controller != actor:
        raise GameRuleError("Unbound Flourishing double-X controller does not match actor")
    target_item_id = effect.get("target_item_id")
    if not isinstance(target_item_id, str) or not target_item_id:
        raise GameRuleError("Unbound Flourishing double-X requires target_item_id")
    item = _find_stack_item(host, target_item_id)
    if item is None:
        raise GameRuleError(f"Target spell {target_item_id!r} is no longer on the stack")
    if item.kind != "spell":
        raise GameRuleError("Unbound Flourishing double-X only applies to permanent spells")
    if item.controller != actor:
        raise GameRuleError("Unbound Flourishing double-X only applies to spells you control")
    factor = effect.get("factor", 2)
    if factor != 2:
        raise GameRuleError("Unbound Flourishing double-X requires factor=2")
    copies = effect.get("copies", 1)
    if type(copies) is not int or copies < 0:
        raise GameRuleError("Unbound Flourishing copy count must be a nonnegative integer")
    return apply_unbound_flourishing_double_x(item, copies=copies)


def apply_unbound_flourishing_copy_x_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str = COPY_X_OPERATION,
    reason: str = "Unbound Flourishing copy X object",
) -> Any:
    """Execute ``unbound_flourishing_copy_x_object`` by pushing a copy onto the stack."""
    from ..model import StackItem

    del reason
    if operation != COPY_X_OPERATION:
        raise GameRuleError(f"Unsupported Unbound Flourishing operation {operation!r}")
    declared_controller = effect.get("controller")
    if declared_controller is not None and declared_controller != actor:
        raise GameRuleError("Unbound Flourishing copy-X controller does not match actor")
    copied_item_id = effect.get("copied_item_id")
    if not isinstance(copied_item_id, str) or not copied_item_id:
        raise GameRuleError("Unbound Flourishing copy-X requires copied_item_id")
    original = _find_stack_item(host, copied_item_id)
    if original is None:
        raise GameRuleError(f"Copied object {copied_item_id!r} is no longer on the stack")
    if original.kind not in {"spell", "activated_ability"}:
        raise GameRuleError(
            "Unbound Flourishing only copies instant/sorcery spells or activated abilities"
        )
    if original.controller != actor:
        raise GameRuleError("Unbound Flourishing only copies spells or abilities you control")
    new_targets = effect.get("new_targets")
    plan_payload = {
        **dict(effect),
        "controller": actor,
        "copied_item_id": original.stack_id,
        "copied_kind": original.kind,
        "x_value": int(original.x_value or 0),
        "existing_targets": list(effect.get("existing_targets") or original.targets or ()),
    }
    resolved = apply_unbound_flourishing_copy_plan(
        plan_payload,
        new_targets=new_targets if new_targets is not None else None,
    )
    copy_kind = "spell_copy" if original.kind == "spell" else "activated_ability_copy"
    ref = host._next_ref("S")
    copy_context = {
        **dict(getattr(original, "context", {}) or {}),
        "is_copy": True,
        "retargeted": resolved["retargeted"],
        "copied_from_stack_id": original.stack_id,
        "op": COPY_X_OPERATION,
        COPY_MARKER_FIELD: 1,
    }
    copy_item = StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind=copy_kind,
        controller=actor,
        label=f"{original.label} (copy)",
        source_object_id=original.source_object_id,
        card_object_id=original.card_object_id,
        semantic_key=original.semantic_key,
        targets=list(resolved["targets"]),
        x_value=original.x_value,
        visibility=list(original.visibility),
        context=copy_context,
    )
    host.state.stack.append(copy_item)
    return copy_item


UNBOUND_FLOURISHING_EFFECT_HANDLERS: dict[str, Any] = {
    DOUBLE_X_OPERATION: apply_unbound_flourishing_double_x_effect,
    COPY_X_OPERATION: apply_unbound_flourishing_copy_x_effect,
}
