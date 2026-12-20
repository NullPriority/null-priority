"""Semantic choice handlers for Coral Fighters (look at top card of defending
player's library, may put on bottom) and Hex Parasite ({X}{B/P}: remove up to X
counters from target permanent, +1/+0 until end of turn per counter removed).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.unblocked_top_library_peek_and_counter_strip_pump import (
    CORAL_FIGHTERS_CAPABILITY,
    CORAL_FIGHTERS_HANDLER_ID,
    CORAL_FIGHTERS_NAME,
    CORAL_FIGHTERS_OP,
    CoralFightersIntent,
    HEX_PARASITE_CAPABILITY,
    HEX_PARASITE_HANDLER_ID,
    HEX_PARASITE_NAME,
    HEX_PARASITE_OP,
    HexParasiteIntent,
    _player_in_game,
    is_legal_hex_parasite_target,
    permanent_counters_map,
    top_library_card_ref,
    validate_counter_removals,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import (
    shared_extract_str_01e289f5 as _extract_str,
)


def _normalize_removals_mapping(raw: Any) -> dict[str, int]:
    if raw is None:
        return {}
    if isinstance(raw, Mapping):
        return {str(k): int(v) for k, v in raw.items()}
    if isinstance(raw, (list, tuple)):
        out: dict[str, int] = {}
        for entry in raw:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                out[str(entry[0])] = int(entry[1])
        return out
    raise SemanticChoiceError(
        f"{HEX_PARASITE_NAME}: unsupported counter_removals format {type(raw).__name__}"
    )


def _encode_allocation(alloc: Mapping[str, int]) -> str:
    ordered = {k: int(v) for k, v in sorted(alloc.items()) if int(v) > 0}
    return json.dumps(ordered, separators=(",", ":"), sort_keys=True)


def _decode_allocation(raw: str) -> dict[str, int]:
    try:
        parsed = json.loads(raw)
    except Exception as exc:
        raise SemanticChoiceError(
            f"{HEX_PARASITE_NAME}: invalid counter allocation choice {raw!r}"
        ) from exc
    if not isinstance(parsed, Mapping):
        raise SemanticChoiceError(
            f"{HEX_PARASITE_NAME}: counter allocation must be a JSON object"
        )
    out: dict[str, int] = {}
    for k, v in parsed.items():
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            raise SemanticChoiceError(
                f"{HEX_PARASITE_NAME}: invalid count {v!r} for counter {k!r}"
            )
        if v > 0:
            out[str(k)] = v
    return out


def _bounded_allocation_keys(
    available: Mapping[str, int],
    x_value: int,
    max_options: int = 64,
) -> tuple[str, ...]:
    """Enumerate legal removal allocations up to ``x_value`` deterministically.

    For large counter spaces, always includes the empty allocation, single-kind
    maximums, and greedy fills so the legal set stays bounded and deterministic.
    """
    types = sorted((k, int(v)) for k, v in available.items() if int(v) > 0)
    results: list[str] = []
    seen: set[str] = set()

    def _add(alloc: Mapping[str, int]) -> None:
        key = _encode_allocation(alloc)
        if key not in seen and len(results) < max_options:
            seen.add(key)
            results.append(key)

    _add({})
    for ctype, avail in types:
        cap = min(avail, x_value)
        if cap > 0:
            _add({ctype: cap})

    def _dfs(idx: int, remaining: int, current: dict[str, int]) -> None:
        if len(results) >= max_options:
            return
        if idx >= len(types) or remaining == 0:
            _add(current)
            return
        ctype, avail = types[idx]
        cap = min(avail, remaining)
        for take in range(cap, -1, -1):
            if take > 0:
                current[ctype] = take
            else:
                current.pop(ctype, None)
            _dfs(idx + 1, remaining - take, current)
            if len(results) >= max_options:
                return
        current.pop(ctype, None)

    _dfs(0, x_value, {})
    return tuple(results)


# ---------------------------------------------------------------------------
# Coral Fighters
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CoralFightersChoiceHandler:
    handler_id: str = CORAL_FIGHTERS_HANDLER_ID
    operation: str = CORAL_FIGHTERS_OP
    capability: str = CORAL_FIGHTERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 401.1",
        "CR 401.3",
        "CR 509.1",
        "CR 509.1h",
        "CR 603.2",
    )
    capability_dependencies: tuple[str, ...] = (CORAL_FIGHTERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        defending_player = str(effect.get("defending_player") or "")
        entered_attacking = bool(effect.get("entered_attacking", False))

        if not defending_player or not _player_in_game(host_or_query, defending_player):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="coral_fighters_no_defending_player"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    CoralFightersIntent(
                        controller=controller,
                        source_ref=source_ref,
                        defending_player=defending_player,
                        top_card_ref="",
                        put_on_bottom=False,
                        library_empty=True,
                        entered_attacking=entered_attacking,
                    ),
                ),
            )

        top_ref = top_library_card_ref(host_or_query, defending_player)
        if not top_ref:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="coral_fighters_empty_library"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    CoralFightersIntent(
                        controller=controller,
                        source_ref=source_ref,
                        defending_player=defending_player,
                        top_card_ref="",
                        put_on_bottom=False,
                        library_empty=True,
                        entered_attacking=entered_attacking,
                    ),
                ),
            )

        if "put_on_bottom" in effect:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="coral_fighters_explicit_decision"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    CoralFightersIntent(
                        controller=controller,
                        source_ref=source_ref,
                        defending_player=defending_player,
                        top_card_ref=top_ref,
                        put_on_bottom=bool(effect.get("put_on_bottom")),
                        library_empty=False,
                        entered_attacking=entered_attacking,
                    ),
                ),
            )

        # Keep top_card_ref strictly out of public_context (hidden information).
        continuation = {
            "op": CORAL_FIGHTERS_OP,
            "controller": controller,
            "source_ref": source_ref,
            "defending_player": defending_player,
            "top_card_ref": top_ref,
            "entered_attacking": entered_attacking,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{CORAL_FIGHTERS_NAME}: You looked at the top card of "
                f"{defending_player}'s library. Put it on the bottom?"
            ),
            choice=ScalarChoice(
                field_name="decision",
                legal_values=("bottom", "top"),
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "defending_player": defending_player,
                    "phase": "may_put_on_bottom",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        del host_or_query, request
        if isinstance(response, Mapping) and isinstance(response.get("put_on_bottom"), bool):
            put_on_bottom = bool(response["put_on_bottom"])
        else:
            raw = _extract_str(response, "decision", "value", "choice").casefold()
            if raw == "bottom":
                put_on_bottom = True
            elif raw == "top":
                put_on_bottom = False
            else:
                raise SemanticChoiceError(
                    f"{CORAL_FIGHTERS_NAME}: illegal decision {raw!r}; expected 'bottom' or 'top'"
                )
        return SemanticChoiceCompletion(
            intents=(
                CoralFightersIntent(
                    controller=str(continuation_effect.get("controller") or ""),
                    source_ref=str(continuation_effect.get("source_ref") or ""),
                    defending_player=str(continuation_effect.get("defending_player") or ""),
                    top_card_ref=str(continuation_effect.get("top_card_ref") or ""),
                    put_on_bottom=put_on_bottom,
                    library_empty=False,
                    entered_attacking=bool(continuation_effect.get("entered_attacking", False)),
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Hex Parasite
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class HexParasiteChoiceHandler:
    handler_id: str = HEX_PARASITE_HANDLER_ID
    operation: str = HEX_PARASITE_OP
    capability: str = HEX_PARASITE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.4f",
        "CR 115.1c",
        "CR 122.1",
        "CR 514.2",
        "CR 602.2",
        "CR 608.2b",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (HEX_PARASITE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        target_ref = str(effect.get("target_ref") or "")
        raw_x = effect.get("x_value", 0)
        if isinstance(raw_x, bool) or not isinstance(raw_x, int) or raw_x < 0:
            raise SemanticChoiceError(
                f"{HEX_PARASITE_NAME}: X must be a non-negative integer, got {raw_x!r}"
            )
        x_value = raw_x
        phyrexian_mode = str(effect.get("phyrexian_mode") or "mana").casefold()
        if phyrexian_mode not in ("mana", "life"):
            raise SemanticChoiceError(
                f"{HEX_PARASITE_NAME}: phyrexian_mode must be 'mana' or 'life', got {phyrexian_mode!r}"
            )
        pay_phyrexian_cost = bool(effect.get("pay_phyrexian_cost", False))
        target_illegal = bool(effect.get("target_illegal", False))
        turn_seq_raw = effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )

        if target_illegal or not is_legal_hex_parasite_target(
            host_or_query, controller, target_ref
        ):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="hex_parasite_target_illegal"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    HexParasiteIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        x_value=x_value,
                        counter_removals=(),
                        phyrexian_mode=phyrexian_mode,
                        pay_phyrexian_cost=pay_phyrexian_cost,
                        target_illegal=True,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        available = permanent_counters_map(host_or_query, target_ref)
        if "counter_removals" in effect:
            requested = _normalize_removals_mapping(effect.get("counter_removals"))
            validated = validate_counter_removals(available, requested, x_value)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="hex_parasite_explicit_removals"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    HexParasiteIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        x_value=x_value,
                        counter_removals=tuple(sorted(validated.items())),
                        phyrexian_mode=phyrexian_mode,
                        pay_phyrexian_cost=pay_phyrexian_cost,
                        target_illegal=False,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        total_available = sum(available.values())
        if x_value == 0 or total_available == 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="hex_parasite_no_counters_to_remove"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    HexParasiteIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        x_value=x_value,
                        counter_removals=(),
                        phyrexian_mode=phyrexian_mode,
                        pay_phyrexian_cost=pay_phyrexian_cost,
                        target_illegal=False,
                        turn_sequence=turn_seq,
                    ),
                ),
            )

        legal_options = _bounded_allocation_keys(available, x_value)
        continuation = {
            "op": HEX_PARASITE_OP,
            "controller": controller,
            "source_ref": source_ref,
            "target_ref": target_ref,
            "x_value": x_value,
            "phyrexian_mode": phyrexian_mode,
            "pay_phyrexian_cost": pay_phyrexian_cost,
            "turn_sequence": turn_seq,
            "available_counters": available,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{HEX_PARASITE_NAME}: Choose up to {x_value} counter(s) to remove "
                f"from {target_ref}."
            ),
            choice=ScalarChoice(
                field_name="counter_selection",
                legal_values=legal_options,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "target_ref": target_ref,
                    "x_value": x_value,
                    "available_counters": dict(sorted(available.items())),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        del request
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        target_ref = str(continuation_effect.get("target_ref") or "")
        x_value = int(continuation_effect.get("x_value", 0))
        phyrexian_mode = str(continuation_effect.get("phyrexian_mode") or "mana")
        pay_phyrexian_cost = bool(continuation_effect.get("pay_phyrexian_cost", False))
        turn_seq_raw = continuation_effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )

        if isinstance(response, Mapping) and "counter_removals" in response:
            requested = _normalize_removals_mapping(response["counter_removals"])
        else:
            raw = _extract_str(response, "counter_selection", "value", "choice")
            requested = _decode_allocation(raw)

        available = permanent_counters_map(host_or_query, target_ref)
        if not available and isinstance(continuation_effect.get("available_counters"), Mapping):
            available = {
                str(k): int(v) for k, v in continuation_effect["available_counters"].items()
            }
        validated = validate_counter_removals(available, requested, x_value)
        return SemanticChoiceCompletion(
            intents=(
                HexParasiteIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    x_value=x_value,
                    counter_removals=tuple(sorted(validated.items())),
                    phyrexian_mode=phyrexian_mode,
                    pay_phyrexian_cost=pay_phyrexian_cost,
                    target_illegal=False,
                    turn_sequence=turn_seq,
                ),
            ),
        )


UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_CHOICE_HANDLERS: tuple[Any, ...] = (
    CoralFightersChoiceHandler(),
    HexParasiteChoiceHandler(),
)


def register_unblocked_top_library_peek_and_counter_strip_pump_choices(
    registry: Any,
) -> None:
    """Register Coral Fighters and Hex Parasite choice handlers."""
    for handler in UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "CoralFightersChoiceHandler",
    "HexParasiteChoiceHandler",
    "UNBLOCKED_TOP_LIBRARY_PEEK_AND_COUNTER_STRIP_PUMP_CHOICE_HANDLERS",
    "register_unblocked_top_library_peek_and_counter_strip_pump_choices",
)
