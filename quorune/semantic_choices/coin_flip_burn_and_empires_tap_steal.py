"""Semantic choice handlers for Goblin Bangchuckers and Crown of Empires."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.coin_flip_burn_and_empires_tap_steal import (
    CROWN_OF_EMPIRES_CAPABILITY,
    CROWN_OF_EMPIRES_HANDLER_ID,
    CROWN_OF_EMPIRES_NAME,
    CROWN_OF_EMPIRES_OP,
    GOBLIN_BANGCHUCKERS_CAPABILITY,
    GOBLIN_BANGCHUCKERS_DAMAGE,
    GOBLIN_BANGCHUCKERS_HANDLER_ID,
    GOBLIN_BANGCHUCKERS_NAME,
    GOBLIN_BANGCHUCKERS_OP,
    CrownOfEmpiresIntent,
    GoblinBangchuckersIntent,
    _card_by_ref,
    _is_any_target_permanent,
    _is_creature,
    _is_legal_player_target,
    _normalize_player_ref,
    _resolve_state,
    legal_bangchuckers_targets,
    legal_crown_targets,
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
from .semantic_choice_helpers_01 import (
    shared_extract_str_01e289f5 as _extract_str,
)


# ---------------------------------------------------------------------------
# Goblin Bangchuckers
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GoblinBangchuckersChoiceHandler:
    handler_id: str = GOBLIN_BANGCHUCKERS_HANDLER_ID
    operation: str = GOBLIN_BANGCHUCKERS_OP
    capability: str = GOBLIN_BANGCHUCKERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1c",
        "CR 120.3",
        "CR 602.2",
        "CR 602.2b",
        "CR 608.2b",
        "CR 705.1",
        "CR 705.2",
    )
    capability_dependencies: tuple[str, ...] = (
        "damage.amount.positive",
        "random.coin.source_damage_or_transformed_return",
    )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        state = _resolve_state(host_or_query)
        controller = str(
            effect.get("controller")
            or effect.get("player")
            or getattr(item, "controller", "")
            or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        item_ctx = getattr(item, "context", None) or {}
        targets = getattr(item, "targets", ()) or ()

        target_ref = str(effect.get("target_ref") or item_ctx.get("target_ref") or "")
        target_player = str(
            effect.get("target_player") or item_ctx.get("target_player") or ""
        )
        if not target_ref and not target_player and targets:
            first = str(targets[0])
            if first.startswith("player:"):
                target_player = _normalize_player_ref(first)
            else:
                target_ref = first
        if target_ref.startswith("player:") and not target_player:
            target_player = _normalize_player_ref(target_ref)

        instruction_key = str(
            effect.get("instruction_key")
            or item_ctx.get("instruction_key")
            or f"{GOBLIN_BANGCHUCKERS_HANDLER_ID}:{getattr(item, 'ref', source_ref)}"
        )
        coin_won_raw = effect.get("coin_won")
        if coin_won_raw is None and isinstance(item_ctx, Mapping):
            coin_won_raw = item_ctx.get("coin_won")
        coin_won = coin_won_raw if isinstance(coin_won_raw, bool) else None

        base_continuation: dict[str, Any] = {
            "controller": controller,
            "source_ref": source_ref,
            "target_ref": target_ref,
            "target_player": _normalize_player_ref(target_player),
            "instruction_key": instruction_key,
            "damage": int(effect.get("damage", GOBLIN_BANGCHUCKERS_DAMAGE)),
            "phase": "choose_target",
        }
        if coin_won is not None:
            base_continuation["coin_won"] = coin_won

        # Phase 1: If no target has been locked in yet, choose any target.
        # Ruling (2011-09-22): You choose the target when you activate the ability;
        # the coin flip is NOT performed here and NEVER exposed before resolution.
        if not target_ref and not target_player:
            legal = tuple(legal_bangchuckers_targets(host_or_query))
            if not legal:
                base_continuation["phase"] = "no_legal_targets"
                base_continuation["target_illegal"] = True
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_targets"),
                    continuation_effect=FrozenMap(base_continuation),
                    preparation_intents=(),
                )
            request = SemanticChoiceRequest(
                prompt=f"{GOBLIN_BANGCHUCKERS_NAME}: Choose any target for 2 damage.",
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    visibility="public",
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "source_ref": source_ref,
                        "damage": GOBLIN_BANGCHUCKERS_DAMAGE,
                        "phase": "choose_target",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(base_continuation),
                preparation_intents=(),
            )

        # Phase 2 (resolution): Check target legality before flipping the coin.
        # Ruling (2011-09-22): If the target is illegal when the ability tries to
        # resolve, it won't resolve — do NOT flip a coin and deal NO damage.
        if target_player:
            legal_now = _is_legal_player_target(
                host_or_query, state, _normalize_player_ref(target_player)
            )
        else:
            target_card = _card_by_ref(host_or_query, target_ref)
            legal_now = _is_any_target_permanent(host_or_query, target_card)

        if not legal_now or bool(effect.get("target_illegal", False)):
            base_continuation["phase"] = "illegal_target"
            base_continuation["target_illegal"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="illegal_target"),
                continuation_effect=FrozenMap(base_continuation),
                preparation_intents=(),
            )

        # Target is legal at resolution: ask for coin call (never revealing outcome).
        base_continuation["phase"] = "coin_call"
        base_continuation["target_illegal"] = False
        request = SemanticChoiceRequest(
            prompt=f"{GOBLIN_BANGCHUCKERS_NAME}: Call the coin flip (heads or tails).",
            choice=ScalarChoice(
                field_name="coin_call",
                legal_values=("heads", "tails"),
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "target_player": _normalize_player_ref(target_player),
                    "damage": GOBLIN_BANGCHUCKERS_DAMAGE,
                    "phase": "coin_call",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(base_continuation),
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
        phase = str(continuation_effect.get("phase") or "")
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        target_ref = str(continuation_effect.get("target_ref") or "")
        target_player = str(continuation_effect.get("target_player") or "")
        instruction_key = str(continuation_effect.get("instruction_key") or "")
        damage = int(continuation_effect.get("damage", GOBLIN_BANGCHUCKERS_DAMAGE))
        coin_won_raw = continuation_effect.get("coin_won")
        coin_won = coin_won_raw if isinstance(coin_won_raw, bool) else None

        if phase in ("no_legal_targets", "illegal_target") or bool(
            continuation_effect.get("target_illegal", False)
        ):
            return SemanticChoiceCompletion(
                intents=(
                    GoblinBangchuckersIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        target_player=target_player,
                        target_illegal=True,
                        damage=damage,
                    ),
                ),
            )

        if phase == "choose_target":
            chosen = ""
            if isinstance(response, Mapping):
                raw_val = response.get("target_ref") or response.get("value") or response.get("choice")
                if isinstance(raw_val, (list, tuple)):
                    chosen = str(raw_val[0]) if raw_val else ""
                elif raw_val is not None:
                    chosen = str(raw_val)
            else:
                chosen = _extract_str(response, "target_ref", "value", "choice")
            if not chosen:
                raise SemanticChoiceError(
                    f"{GOBLIN_BANGCHUCKERS_NAME}: target_ref must be selected"
                )
            if chosen.startswith("player:"):
                target_player = _normalize_player_ref(chosen)
                target_ref = chosen
            else:
                target_ref = chosen
                target_player = ""
            coin_call = "heads"
            if isinstance(response, Mapping) and response.get("coin_call") in ("heads", "tails"):
                coin_call = str(response["coin_call"])
            return SemanticChoiceCompletion(
                intents=(
                    GoblinBangchuckersIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        target_player=target_player,
                        coin_call=coin_call,
                        coin_won=coin_won,
                        instruction_key=instruction_key,
                        target_illegal=False,
                        damage=damage,
                    ),
                ),
            )

        # Phase == "coin_call"
        coin_call = _extract_str(response, "coin_call", "value", "choice").casefold()
        if coin_call not in ("heads", "tails"):
            raise SemanticChoiceError(
                f"{GOBLIN_BANGCHUCKERS_NAME}: invalid coin_call {coin_call!r}; expected 'heads' or 'tails'"
            )
        return SemanticChoiceCompletion(
            intents=(
                GoblinBangchuckersIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    target_player=target_player,
                    coin_call=coin_call,
                    coin_won=coin_won,
                    instruction_key=instruction_key,
                    target_illegal=False,
                    damage=damage,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Crown of Empires
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CrownOfEmpiresChoiceHandler:
    handler_id: str = CROWN_OF_EMPIRES_HANDLER_ID
    operation: str = CROWN_OF_EMPIRES_OP
    capability: str = CROWN_OF_EMPIRES_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1c",
        "CR 602.2",
        "CR 608.2b",
        "CR 613.1b",
        "CR 614.1",
        "CR 701.26a",
    )
    capability_dependencies: tuple[str, ...] = (
        "control.gain_indefinite_zone_object",
        "permanent.tap.effect",
    )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller")
            or effect.get("player")
            or getattr(item, "controller", "")
            or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", "") or "")
        item_ctx = getattr(item, "context", None) or {}
        targets = getattr(item, "targets", ()) or ()

        target_ref = str(effect.get("target_ref") or item_ctx.get("target_ref") or "")
        if not target_ref and targets:
            target_ref = str(targets[0])

        continuation: dict[str, Any] = {
            "controller": controller,
            "source_ref": source_ref,
            "target_ref": target_ref,
            "stack_ref": stack_ref,
        }

        # Ruling (2011-09-22): Do NOT cache Scepter/Throne artifact control here!
        # Whether you control artifacts named Scepter of Empires and Throne of
        # Empires is checked LIVE at resolution inside the intent executor.
        if not target_ref:
            legal = tuple(legal_crown_targets(host_or_query))
            if not legal:
                continuation["target_illegal"] = True
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_targets"),
                    continuation_effect=FrozenMap(continuation),
                    preparation_intents=(),
                )
            request = SemanticChoiceRequest(
                prompt=f"{CROWN_OF_EMPIRES_NAME}: Choose target creature.",
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    visibility="public",
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "source_ref": source_ref,
                        "phase": "choose_target",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        target_card = _card_by_ref(host_or_query, target_ref)
        if not _is_creature(host_or_query, target_card) or bool(
            effect.get("target_illegal", False)
        ):
            continuation["target_illegal"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="illegal_target"),
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        continuation["target_illegal"] = False
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_crown_of_empires"),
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
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        stack_ref = str(continuation_effect.get("stack_ref") or "")
        target_ref = str(continuation_effect.get("target_ref") or "")
        target_illegal = bool(continuation_effect.get("target_illegal", False))

        if not target_ref and not target_illegal:
            if isinstance(response, Mapping):
                raw_val = response.get("target_ref") or response.get("value") or response.get("choice")
                if isinstance(raw_val, (list, tuple)):
                    target_ref = str(raw_val[0]) if raw_val else ""
                elif raw_val is not None:
                    target_ref = str(raw_val)
            else:
                target_ref = _extract_str(response, "target_ref", "value", "choice")
            if not target_ref:
                raise SemanticChoiceError(
                    f"{CROWN_OF_EMPIRES_NAME}: target_ref must be selected"
                )

        return SemanticChoiceCompletion(
            intents=(
                CrownOfEmpiresIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    target_illegal=target_illegal,
                    stack_ref=stack_ref,
                ),
            ),
        )


COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_CHOICE_HANDLERS: tuple[Any, ...] = (
    GoblinBangchuckersChoiceHandler(),
    CrownOfEmpiresChoiceHandler(),
)

__all__ = [
    "GoblinBangchuckersChoiceHandler",
    "CrownOfEmpiresChoiceHandler",
    "COIN_FLIP_BURN_AND_EMPIRES_TAP_STEAL_CHOICE_HANDLERS",
]
