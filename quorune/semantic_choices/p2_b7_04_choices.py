"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-304``
(``p2-b7-04``).

1. ``LightUpTheNightDamageChoiceHandler`` — Chooses any target (in-game player
   encoded as ``player:<seat>``, or battlefield creature / planeswalker ref).
   Deals ``X`` damage to a player, or ``X + 1`` damage to a creature or
   planeswalker.
2. ``LightUpTheNightFlashbackChoiceHandler`` — Chooses ``X >= 1`` and the
   planeswalker loyalty counters to remove for Flashback.
3. ``SearingBloodChoiceHandler`` — Chooses target creature on the battlefield.
   Deals 2 damage and installs a CR 603.7 delayed trigger for 3 damage to its
   controller when it dies this turn.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_04_runtime import (
    LIGHT_UP_THE_NIGHT_DAMAGE_CAPABILITY,
    LIGHT_UP_THE_NIGHT_DAMAGE_HANDLER_ID,
    LIGHT_UP_THE_NIGHT_DAMAGE_OP,
    LIGHT_UP_THE_NIGHT_FLASHBACK_CAPABILITY,
    LIGHT_UP_THE_NIGHT_FLASHBACK_HANDLER_ID,
    LIGHT_UP_THE_NIGHT_FLASHBACK_OP,
    LIGHT_UP_THE_NIGHT_NAME,
    PLAYER_TARGET_PREFIX,
    SEARING_BLOOD_CAPABILITY,
    SEARING_BLOOD_HANDLER_ID,
    SEARING_BLOOD_NAME,
    SEARING_BLOOD_OP,
    LightUpTheNightDamageIntent,
    LightUpTheNightFlashbackIntent,
    SearingBloodIntent,
    legal_controlled_planeswalkers_with_loyalty,
    legal_light_up_the_night_targets,
    legal_searing_blood_targets,
    total_available_loyalty_counters,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _extract_scalar_str(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "target"):
            if key in response:
                return _extract_scalar_str(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected scalar value for '{field_name}', got {response!r}"
    )


def _extract_x_value(item: Any, effect: Mapping[str, Any], default: int = 0) -> int:
    for source in (effect, getattr(item, "context", None) or {}):
        if isinstance(source, Mapping):
            for key in ("x_value", "x", "X"):
                if key in source and source[key] is not None:
                    val = source[key]
                    if isinstance(val, int) and not isinstance(val, bool):
                        return val
    return default


def _parse_loyalty_removals(
    response: Any,
    legal_pws: dict[str, int],
) -> tuple[int, tuple[tuple[str, int], ...]]:
    """Accept either:
    - ``{"x_value": int, "removals": {ref: count} | [(ref, count), ...]}``
    - ``{"removals": {ref: count}}``
    - ``{ref: count}``
    - ``str`` ref (removes 1 loyalty counter from that planeswalker)
    """
    raw_x: int | None = None
    raw_removals: Any = None
    if isinstance(response, str):
        raw_removals = ((response, 1),)
    elif isinstance(response, Mapping):
        if "removals" in response:
            raw_removals = response["removals"]
            if "x_value" in response and response["x_value"] is not None:
                raw_x = int(response["x_value"])
        elif "value" in response:
            return _parse_loyalty_removals(response["value"], legal_pws)
        elif "choice" in response:
            return _parse_loyalty_removals(response["choice"], legal_pws)
        else:
            raw_removals = response
    else:
        raise SemanticChoiceError(
            f"Expected loyalty removal mapping or ref for {LIGHT_UP_THE_NIGHT_NAME}, got {response!r}"
        )

    pairs: list[tuple[str, int]] = []
    if isinstance(raw_removals, Mapping):
        for ref, count in raw_removals.items():
            pairs.append((str(ref), int(count)))
    elif isinstance(raw_removals, (list, tuple)):
        for entry in raw_removals:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                pairs.append((str(entry[0]), int(entry[1])))
            elif isinstance(entry, Mapping) and "ref" in entry:
                pairs.append((str(entry["ref"]), int(entry.get("count", 1))))
            else:
                raise SemanticChoiceError(f"Invalid loyalty removal entry: {entry!r}")
    else:
        raise SemanticChoiceError(f"Invalid loyalty removals: {raw_removals!r}")

    totals: dict[str, int] = {}
    for ref, count in pairs:
        if count <= 0:
            raise SemanticChoiceError(
                f"Loyalty removal count must be positive for {ref!r}, got {count}"
            )
        if ref not in legal_pws:
            raise SemanticChoiceError(
                f"Illegal planeswalker ref for {LIGHT_UP_THE_NIGHT_NAME} flashback: {ref!r}"
            )
        totals[ref] = totals.get(ref, 0) + count
        if totals[ref] > legal_pws[ref]:
            raise SemanticChoiceError(
                f"Cannot remove {totals[ref]} loyalty counters from {ref!r} (has {legal_pws[ref]})"
            )

    computed_x = sum(totals.values())
    if computed_x <= 0:
        raise SemanticChoiceError(
            f"{LIGHT_UP_THE_NIGHT_NAME} flashback requires X >= 1"
        )
    if raw_x is not None and raw_x != computed_x:
        raise SemanticChoiceError(
            f"Declared X={raw_x} does not match removed loyalty total {computed_x}"
        )
    return computed_x, tuple(sorted(totals.items()))


@dataclass(frozen=True)
class LightUpTheNightDamageChoiceHandler:
    handler_id: str = LIGHT_UP_THE_NIGHT_DAMAGE_HANDLER_ID
    operation: str = LIGHT_UP_THE_NIGHT_DAMAGE_OP
    capability: str = LIGHT_UP_THE_NIGHT_DAMAGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3",
        "CR 115.4",
        "CR 120.1",
        "CR 120.3",
        "CR 608.2",
        "CR 614.1a",
    )
    capability_dependencies: tuple[str, ...] = (LIGHT_UP_THE_NIGHT_DAMAGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _extract_x_value(item, effect, default=0)
        legal_targets = legal_light_up_the_night_targets(host_or_query)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{LIGHT_UP_THE_NIGHT_NAME} (X={x_value}): Choose any target "
                "(deals X damage to a player, or X+1 to a creature or planeswalker)."
            ),
            choice=ScalarChoice(
                field_name="target_ref",
                legal_values=legal_targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LIGHT_UP_THE_NIGHT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                }
            ),
        )
        continuation = dict(effect)
        continuation["x_value"] = x_value
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _extract_x_value(item, effect, default=0)
        target_ref = _extract_scalar_str(response, "target_ref")
        legal = tuple(request.choice.legal_values)
        if target_ref not in legal and f"{PLAYER_TARGET_PREFIX}{target_ref}" in legal:
            target_ref = f"{PLAYER_TARGET_PREFIX}{target_ref}"
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {LIGHT_UP_THE_NIGHT_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                LightUpTheNightDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    x_value=x_value,
                ),
            ),
        )


@dataclass(frozen=True)
class LightUpTheNightFlashbackChoiceHandler:
    handler_id: str = LIGHT_UP_THE_NIGHT_FLASHBACK_HANDLER_ID
    operation: str = LIGHT_UP_THE_NIGHT_FLASHBACK_OP
    capability: str = LIGHT_UP_THE_NIGHT_FLASHBACK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3",
        "CR 118.8",
        "CR 122.1h",
        "CR 702.34a",
    )
    capability_dependencies: tuple[str, ...] = (LIGHT_UP_THE_NIGHT_FLASHBACK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        pw_pairs = legal_controlled_planeswalkers_with_loyalty(host_or_query, controller)
        total_loyalty = sum(count for _, count in pw_pairs)
        if total_loyalty <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_planeswalker_loyalty_counters_for_flashback"
                ),
                continuation_effect=FrozenMap({}),
            )
        legal_x = tuple(range(1, total_loyalty + 1))
        request = SemanticChoiceRequest(
            prompt=(
                f"{LIGHT_UP_THE_NIGHT_NAME} Flashback: Pay {{3}}{{R}} and remove "
                "X >= 1 loyalty counters from among planeswalkers you control."
            ),
            choice=ScalarChoice(
                field_name="x_value",
                legal_values=legal_x,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LIGHT_UP_THE_NIGHT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "planeswalkers": tuple(
                        FrozenMap({"ref": ref, "loyalty": count})
                        for ref, count in pw_pairs
                    ),
                    "max_x": total_loyalty,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        pw_pairs = legal_controlled_planeswalkers_with_loyalty(host_or_query, controller)
        legal_pws = dict(pw_pairs)
        x_value, removals = _parse_loyalty_removals(response, legal_pws)
        enforce_mana = bool(effect.get("enforce_mana", False))
        move_to_stack = bool(effect.get("move_to_stack", False))
        return SemanticChoiceCompletion(
            intents=(
                LightUpTheNightFlashbackIntent(
                    controller=controller,
                    source_ref=source_ref,
                    x_value=x_value,
                    removals=removals,
                    enforce_mana=enforce_mana,
                    move_to_stack=move_to_stack,
                ),
            ),
        )


@dataclass(frozen=True)
class SearingBloodChoiceHandler:
    handler_id: str = SEARING_BLOOD_HANDLER_ID
    operation: str = SEARING_BLOOD_OP
    capability: str = SEARING_BLOOD_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 120.3",
        "CR 603.7",
        "CR 608.2",
        "CR 700.4",
    )
    capability_dependencies: tuple[str, ...] = (SEARING_BLOOD_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_searing_blood_targets(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SEARING_BLOOD_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SEARING_BLOOD_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {SEARING_BLOOD_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                SearingBloodIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
        )


P2_B7_04_CHOICE_HANDLERS = (
    LightUpTheNightDamageChoiceHandler(),
    LightUpTheNightFlashbackChoiceHandler(),
    SearingBloodChoiceHandler(),
)
