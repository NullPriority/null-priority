"""Semantic choice handlers for Corpse Lunge (exile a creature card from your
graveyard as an additional cost; deal damage equal to its power to target
creature) and Gutter Grime (whenever a nontoken creature you control dies, put
a slime counter on it, then create a linked green Ooze creature token).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.exile_gy_power_burn_and_death_slime_token import (
    CORPSE_LUNGE_CAPABILITY,
    CORPSE_LUNGE_HANDLER_ID,
    CORPSE_LUNGE_NAME,
    CORPSE_LUNGE_OP,
    GUTTER_GRIME_CAPABILITY,
    GUTTER_GRIME_HANDLER_ID,
    GUTTER_GRIME_NAME,
    GUTTER_GRIME_OP,
    CorpseLungeIntent,
    GutterGrimeIntent,
    card_power_value,
    is_corpse_lunge_target_legal,
    legal_graveyard_creature_refs,
    slime_counter_count,
)
from ..semantic_runtime.semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, field_name: str) -> str:
    """Extract exactly one object ref from common response shapes."""
    raw: Any = None
    if isinstance(response, Mapping):
        if field_name in response:
            raw = response[field_name]
        elif "refs" in response:
            raw = response["refs"]
        elif "ref" in response:
            raw = response["ref"]
        elif "value" in response:
            raw = response["value"]
        elif "choices" in response:
            raw = response["choices"]
    elif hasattr(response, field_name):
        raw = getattr(response, field_name)
    elif hasattr(response, "values") and not isinstance(response, (str, bytes)):
        raw = getattr(response, "values")
    else:
        raw = response

    if raw is None or raw == "" or raw == ():
        raise SemanticChoiceError(
            f"Expected exactly 1 object ref for {field_name!r}, got empty response"
        )
    if isinstance(raw, str):
        return raw
    if isinstance(raw, (list, tuple, set, frozenset)):
        items = [str(r) for r in raw if r is not None and str(r)]
        if len(items) != 1:
            raise SemanticChoiceError(
                f"Expected exactly 1 object ref for {field_name!r}, got {len(items)}"
            )
        return items[0]
    raise SemanticChoiceError(
        f"Invalid object choice response for {field_name!r}: {response!r}"
    )


def _optional_int(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


# ---------------------------------------------------------------------------
# Corpse Lunge
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CorpseLungeChoiceHandler:
    """Choice handler for Corpse Lunge:

    - Enforces exiling **exactly one** creature card from your graveyard as an
      additional cost (cannot choose 0, cannot choose 2+; ruling 2013-04-15).
    - Once the additional cost is paid (``cost_paid=True`` or ``exiled_card_ref``
      already recorded), does not re-prompt; resolves damage or fizzles cleanly
      if the target creature became illegal (CR 608.2b).
    - Exiled creature stays in exile even if Corpse Lunge fizzles.
    """

    handler_id: str = CORPSE_LUNGE_HANDLER_ID
    operation: str = CORPSE_LUNGE_OP
    capability: str = CORPSE_LUNGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 118.8",
        "CR 118.12",
        "CR 120.1",
        "CR 120.3",
        "CR 601.2c",
        "CR 601.2h",
        "CR 601.2i",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (CORPSE_LUNGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = getattr(item, "targets", ()) or ()
        target_ref = str(
            effect.get("target_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        exiled_ref = str(effect.get("exiled_card_ref") or "")
        cost_paid = bool(effect.get("cost_paid", False)) or bool(exiled_ref)
        exiled_power_raw = _optional_int(effect.get("exiled_power"))
        turn_seq = _optional_int(effect.get("turn_sequence"))

        target_legal = is_corpse_lunge_target_legal(
            host_or_query, controller, target_ref
        )

        # Additional cost already paid -> resolve directly (no prompt).
        if cost_paid:
            exiled_power = exiled_power_raw
            if exiled_power is None and exiled_ref:
                exiled_card = _card_by_ref(host_or_query, exiled_ref)
                exiled_power = card_power_value(host_or_query, exiled_card)
            resolved_power = int(exiled_power or 0)
            intent = CorpseLungeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                exiled_card_ref=exiled_ref,
                exiled_power=resolved_power,
                cost_paid=True,
                target_legal=target_legal,
                turn_sequence=turn_seq,
            )
            reason = (
                "cost_paid_resolve_damage"
                if target_legal
                else "target_illegal_fizzle_cost_remains_exiled"
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CORPSE_LUNGE_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": target_ref,
                        "exiled_card_ref": exiled_ref,
                        "exiled_power": resolved_power,
                        "cost_paid": True,
                        "target_legal": target_legal,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason=reason),
            )

        # Additional cost not yet paid -> require exactly 1 creature card from
        # controller's graveyard.
        gy_refs = legal_graveyard_creature_refs(host_or_query, controller)
        if not gy_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CORPSE_LUNGE_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": target_ref,
                        "exiled_card_ref": "",
                        "exiled_power": 0,
                        "cost_paid": False,
                        "target_legal": False,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(
                    CorpseLungeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        exiled_card_ref="",
                        exiled_power=0,
                        cost_paid=False,
                        target_legal=False,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(reason="no_graveyard_creature_to_exile"),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{CORPSE_LUNGE_NAME}: Exile exactly one creature card from your "
                "graveyard as an additional cost."
            ),
            choice=ObjectChoice(
                field_name="exiled_card_ref",
                legal_refs=gy_refs,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                visibility="public",
            ),
            public_context=FrozenMap(
                {
                    "card_name": CORPSE_LUNGE_NAME,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "target_legal": target_legal,
                }
            ),
            simultaneous_actors=(),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CORPSE_LUNGE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "legal_graveyard_creature_refs": gy_refs,
                    "target_legal": target_legal,
                    "turn_sequence": turn_seq,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        _ = item
        controller = str(effect.get("controller") or "")
        source_ref = str(effect.get("source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        turn_seq = _optional_int(effect.get("turn_sequence"))
        legal_refs = tuple(
            str(r) for r in (effect.get("legal_graveyard_creature_refs") or ())
        )
        if not legal_refs:
            legal_refs = legal_graveyard_creature_refs(host_or_query, controller)

        chosen_ref = _extract_single_ref(response, "exiled_card_ref")
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal graveyard creature card for {CORPSE_LUNGE_NAME}: {chosen_ref!r}"
            )

        chosen_card = _card_by_ref(host_or_query, chosen_ref)
        exiled_power = card_power_value(host_or_query, chosen_card)
        target_legal = is_corpse_lunge_target_legal(
            host_or_query, controller, target_ref
        )

        return SemanticChoiceCompletion(
            intents=(
                CorpseLungeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    exiled_card_ref=chosen_ref,
                    exiled_power=exiled_power,
                    cost_paid=False,
                    target_legal=target_legal,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


# ---------------------------------------------------------------------------
# Gutter Grime
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GutterGrimeChoiceHandler:
    """Choice handler for Gutter Grime: non-optional triggered ability that
    auto-continues with an intent to put a slime counter on this specific
    Gutter Grime (if still on the battlefield) and create a linked green Ooze
    creature token.
    """

    handler_id: str = GUTTER_GRIME_HANDLER_ID
    operation: str = GUTTER_GRIME_OP
    capability: str = GUTTER_GRIME_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.1",
        "CR 111.6",
        "CR 122.1",
        "CR 122.1a",
        "CR 208.1",
        "CR 208.2",
        "CR 603.2",
        "CR 603.10a",
        "CR 608.2h",
        "CR 700.4",
        "CR 704.5f",
    )
    capability_dependencies: tuple[str, ...] = (GUTTER_GRIME_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        targets = getattr(item, "targets", ()) or ()
        dying_ref = str(
            effect.get("dying_creature_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        counters_added = int(effect.get("counters_added", 1))
        create_token = bool(effect.get("create_token", True))
        turn_seq = _optional_int(effect.get("turn_sequence"))
        current_slime = slime_counter_count(host_or_query, source_ref)

        intent = GutterGrimeIntent(
            controller=controller,
            source_ref=source_ref,
            dying_creature_ref=dying_ref,
            counters_added=counters_added,
            create_token=create_token,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": GUTTER_GRIME_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "dying_creature_ref": dying_ref,
                    "counters_added": counters_added,
                    "create_token": create_token,
                    "current_slime_counters": current_slime,
                    "turn_sequence": turn_seq,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(reason="non_optional_slime_counter_and_ooze_token"),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        _ = (host_or_query, item, effect, response)
        raise SemanticChoiceError(
            f"{GUTTER_GRIME_NAME} trigger has no interactive choice to complete."
        )


EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_CHOICE_HANDLERS: tuple[Any, ...] = (
    CorpseLungeChoiceHandler(),
    GutterGrimeChoiceHandler(),
)

__all__ = [
    "EXILE_GY_POWER_BURN_AND_DEATH_SLIME_TOKEN_CHOICE_HANDLERS",
    "CorpseLungeChoiceHandler",
    "GutterGrimeChoiceHandler",
]
