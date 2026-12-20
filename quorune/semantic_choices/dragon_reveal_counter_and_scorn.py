"""Semantic choice handlers for dragon-reveal permanent entry counters
(Scaleguard Sentinels) and dragon-reveal conditional hard-counter spells
(Silumgar's Scorn).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.dragon_reveal_counter_and_scorn import (
    SCALEGUARD_SENTINELS_CAPABILITY,
    SCALEGUARD_SENTINELS_HANDLER_ID,
    SCALEGUARD_SENTINELS_NAME,
    SCALEGUARD_SENTINELS_OP,
    SCALEGUARD_SENTINELS_REVEAL_HANDLER_ID,
    SCALEGUARD_SENTINELS_REVEAL_OP,
    SILUMGARS_SCORN_CAPABILITY,
    SILUMGARS_SCORN_HANDLER_ID,
    SILUMGARS_SCORN_NAME,
    SILUMGARS_SCORN_OP,
    SILUMGARS_SCORN_TAX_GENERIC,
    ScaleguardSentinelsIntent,
    SilumgarsScornIntent,
    controls_dragon,
    find_stack_spell,
    is_dragon_card_in_hand,
    legal_hand_dragon_refs,
    legal_stack_spell_refs,
    qualifies_for_dragon_bonus,
)
from ..semantic_runtime.semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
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
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        raw = response.get(field_name)
        if raw is None and "value" in response:
            raw = response.get("value")
        return str(raw) if raw is not None else ""
    if hasattr(response, field_name):
        raw = getattr(response, field_name)
        return str(raw) if raw is not None else ""
    return str(response) if response is not None else ""


def _resolve_dragon_flags(
    host_or_query: Any,
    item: Any,
    effect: Mapping[str, Any],
    controller: str,
    card_name: str,
) -> tuple[bool, str, bool, bool]:
    is_copy = bool(
        effect.get("is_copy", False)
        or getattr(item, "kind", "") in {"spell_copy", "copy"}
    )
    revealed_dragon_ref = str(effect.get("revealed_dragon_ref") or "")
    revealed_dragon = bool(effect.get("revealed_dragon", False))
    if revealed_dragon_ref:
        card = _card_by_ref(host_or_query, revealed_dragon_ref)
        if card is None or not is_dragon_card_in_hand(host_or_query, card, controller):
            raise SemanticChoiceError(
                f"{card_name}: revealed_dragon_ref {revealed_dragon_ref!r} must be a Dragon card in {controller}'s hand"
            )
        revealed_dragon = True
    if "controlled_dragon_on_cast" in effect:
        controlled_dragon_on_cast = bool(effect.get("controlled_dragon_on_cast"))
    else:
        controlled_dragon_on_cast = False if is_copy else controls_dragon(host_or_query, controller)
    return (revealed_dragon, revealed_dragon_ref, controlled_dragon_on_cast, is_copy)


# ---------------------------------------------------------------------------
# Scaleguard Sentinels
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScaleguardSentinelsChoiceHandler:
    handler_id: str = SCALEGUARD_SENTINELS_HANDLER_ID
    operation: str = SCALEGUARD_SENTINELS_OP
    capability: str = SCALEGUARD_SENTINELS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 118.8",
        "CR 122.1a",
        "CR 601.2b",
        "CR 601.2h",
        "CR 614.1c",
        "CR 701.20a",
        "CR 707.10",
    )
    capability_dependencies: tuple[str, ...] = (SCALEGUARD_SENTINELS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        permanent_ref = str(
            effect.get("permanent_ref") or getattr(item, "card_object_id", "") or source_ref
        )
        if not controller:
            raise SemanticChoiceError(f"{SCALEGUARD_SENTINELS_NAME}: missing controller")

        revealed_dragon, revealed_dragon_ref, controlled_dragon_on_cast, is_copy = (
            _resolve_dragon_flags(host_or_query, item, effect, controller, SCALEGUARD_SENTINELS_NAME)
        )

        # If not a copy and reveal choice hasn't been decided yet and controller has
        # Dragon cards in hand, offer optional reveal choice (private to controller).
        reveal_decided = (
            revealed_dragon
            or bool(revealed_dragon_ref)
            or "revealed_dragon" in effect
            or bool(effect.get("reveal_decided", False))
        )
        if not is_copy and not reveal_decided:
            hand_dragons = legal_hand_dragon_refs(host_or_query, controller)
            if hand_dragons:
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=f"{SCALEGUARD_SENTINELS_NAME}: you may reveal a Dragon card from your hand.",
                        choice=ObjectChoice(
                            field_name="revealed_dragon_ref",
                            legal_refs=hand_dragons,
                            zones=("hand",),
                            minimum=0,
                            maximum=1,
                            optional=True,
                            distinct=True,
                            visibility="actor_private",
                        ),
                        public_context=FrozenMap(
                            {
                                "card": SCALEGUARD_SENTINELS_NAME,
                                "controller": controller,
                                "source_ref": source_ref,
                                "permanent_ref": permanent_ref,
                                "stage": "reveal_dragon",
                                "is_copy": is_copy,
                            }
                        ),
                        simultaneous_actors=(controller,),
                    ),
                    continuation_effect=FrozenMap(
                        {
                            "op": self.operation,
                            "controller": controller,
                            "source_ref": source_ref,
                            "permanent_ref": permanent_ref,
                            "controlled_dragon_on_cast": controlled_dragon_on_cast,
                            "is_copy": is_copy,
                            "stage": "reveal_dragon",
                        }
                    ),
                    preparation_intents=(),
                    auto_continue=None,
                )

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="scaleguard_sentinels_entry_resolved"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                ScaleguardSentinelsIntent(
                    controller=controller,
                    source_ref=source_ref,
                    permanent_ref=permanent_ref,
                    revealed_dragon=revealed_dragon,
                    revealed_dragon_ref=revealed_dragon_ref,
                    controlled_dragon_on_cast=controlled_dragon_on_cast,
                    is_copy=is_copy,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation_effect.get("source_ref") or getattr(item, "ref", "") or "")
        permanent_ref = str(
            continuation_effect.get("permanent_ref") or getattr(item, "card_object_id", "") or source_ref
        )
        controlled_dragon_on_cast = bool(continuation_effect.get("controlled_dragon_on_cast", False))
        is_copy = bool(continuation_effect.get("is_copy", False))

        chosen_ref = ""
        if isinstance(response, Mapping):
            raw = response.get("revealed_dragon_ref")
            if raw is None and "value" in response:
                raw = response.get("value")
            if isinstance(raw, (list, tuple)):
                if len(raw) > 1:
                    raise SemanticChoiceError(
                        f"{SCALEGUARD_SENTINELS_NAME}: you may reveal at most one Dragon card"
                    )
                chosen_ref = str(raw[0]) if raw else ""
            elif raw is not None:
                chosen_ref = str(raw)
        elif isinstance(response, (list, tuple)):
            if len(response) > 1:
                raise SemanticChoiceError(
                    f"{SCALEGUARD_SENTINELS_NAME}: you may reveal at most one Dragon card"
                )
            chosen_ref = str(response[0]) if response else ""
        elif isinstance(response, str):
            chosen_ref = response
        elif response is not None:
            raise SemanticChoiceError(
                f"{SCALEGUARD_SENTINELS_NAME}: unsupported reveal response {type(response).__name__}"
            )

        revealed_dragon = False
        if chosen_ref:
            card = _card_by_ref(host_or_query, chosen_ref)
            if card is None or not is_dragon_card_in_hand(host_or_query, card, controller):
                raise SemanticChoiceError(
                    f"{SCALEGUARD_SENTINELS_NAME}: illegal revealed Dragon ref {chosen_ref!r}"
                )
            revealed_dragon = True

        return SemanticChoiceCompletion(
            intents=(
                ScaleguardSentinelsIntent(
                    controller=controller,
                    source_ref=source_ref,
                    permanent_ref=permanent_ref,
                    revealed_dragon=revealed_dragon,
                    revealed_dragon_ref=chosen_ref,
                    controlled_dragon_on_cast=controlled_dragon_on_cast,
                    is_copy=is_copy,
                ),
            ),
            prepend_effects=(),
            repeat_effect=False,
        )


@dataclass(frozen=True)
class ScaleguardSentinelsRevealCostHandler(ScaleguardSentinelsChoiceHandler):
    handler_id: str = SCALEGUARD_SENTINELS_REVEAL_HANDLER_ID
    operation: str = SCALEGUARD_SENTINELS_REVEAL_OP


# ---------------------------------------------------------------------------
# Silumgar's Scorn
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SilumgarsScornChoiceHandler:
    handler_id: str = SILUMGARS_SCORN_HANDLER_ID
    operation: str = SILUMGARS_SCORN_OP
    capability: str = SILUMGARS_SCORN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 118.8",
        "CR 118.12",
        "CR 601.2b",
        "CR 601.2h",
        "CR 701.5a",
        "CR 701.20a",
        "CR 707.10",
    )
    capability_dependencies: tuple[str, ...] = (SILUMGARS_SCORN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if not controller:
            raise SemanticChoiceError(f"{SILUMGARS_SCORN_NAME}: missing controller")

        revealed_dragon, revealed_dragon_ref, controlled_dragon_on_cast, is_copy = (
            _resolve_dragon_flags(host_or_query, item, effect, controller, SILUMGARS_SCORN_NAME)
        )
        dragon_bonus = qualifies_for_dragon_bonus(
            revealed_dragon=revealed_dragon,
            controlled_dragon_on_cast=controlled_dragon_on_cast,
            is_copy=is_copy,
        )

        target_spell_ref = str(effect.get("target_spell_ref") or "")
        if not target_spell_ref:
            legal_spells = legal_stack_spell_refs(host_or_query, exclude_ref=source_ref)
            if not legal_spells:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="silumgars_scorn_no_legal_spell"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{SILUMGARS_SCORN_NAME}: choose target spell.",
                    choice=ObjectChoice(
                        field_name="target_spell_ref",
                        legal_refs=legal_spells,
                        zones=("stack",),
                        minimum=1,
                        maximum=1,
                        optional=False,
                        distinct=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card": SILUMGARS_SCORN_NAME,
                            "controller": controller,
                            "source_ref": source_ref,
                            "stage": "target_spell",
                            "dragon_bonus": dragon_bonus,
                            "is_copy": is_copy,
                        }
                    ),
                    simultaneous_actors=(controller,),
                ),
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "controller": controller,
                        "source_ref": source_ref,
                        "stage": "target_spell",
                        "revealed_dragon": revealed_dragon,
                        "revealed_dragon_ref": revealed_dragon_ref,
                        "controlled_dragon_on_cast": controlled_dragon_on_cast,
                        "is_copy": is_copy,
                    }
                ),
                preparation_intents=(),
                auto_continue=None,
            )

        if dragon_bonus:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="silumgars_scorn_dragon_hard_counter"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SilumgarsScornIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_spell_ref=target_spell_ref,
                        revealed_dragon=revealed_dragon,
                        revealed_dragon_ref=revealed_dragon_ref,
                        controlled_dragon_on_cast=controlled_dragon_on_cast,
                        is_copy=is_copy,
                        target_controller_paid=False,
                    ),
                ),
            )

        if "target_controller_paid" in effect:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="silumgars_scorn_payment_explicit"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SilumgarsScornIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_spell_ref=target_spell_ref,
                        revealed_dragon=revealed_dragon,
                        revealed_dragon_ref=revealed_dragon_ref,
                        controlled_dragon_on_cast=controlled_dragon_on_cast,
                        is_copy=is_copy,
                        target_controller_paid=bool(effect.get("target_controller_paid")),
                    ),
                ),
            )

        stack_item = find_stack_spell(host_or_query, target_spell_ref)
        if stack_item is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="silumgars_scorn_target_missing"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SilumgarsScornIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_spell_ref=target_spell_ref,
                        revealed_dragon=revealed_dragon,
                        revealed_dragon_ref=revealed_dragon_ref,
                        controlled_dragon_on_cast=controlled_dragon_on_cast,
                        is_copy=is_copy,
                        target_controller_paid=False,
                    ),
                ),
            )

        target_controller = str(getattr(stack_item, "controller", "") or "")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SILUMGARS_SCORN_NAME}: {target_controller} may pay "
                    f"{{{SILUMGARS_SCORN_TAX_GENERIC}}} or {target_spell_ref} is countered."
                ),
                choice=ScalarChoice(
                    field_name="pay_decision",
                    legal_values=("pay", "decline"),
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card": SILUMGARS_SCORN_NAME,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_spell_ref": target_spell_ref,
                        "target_controller": target_controller,
                        "tax_mana": f"{{{SILUMGARS_SCORN_TAX_GENERIC}}}",
                        "stage": "pay_tax",
                        "dragon_bonus": False,
                        "is_copy": is_copy,
                    }
                ),
                simultaneous_actors=(target_controller,),
            ),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_spell_ref": target_spell_ref,
                    "target_controller": target_controller,
                    "stage": "pay_tax",
                    "revealed_dragon": revealed_dragon,
                    "revealed_dragon_ref": revealed_dragon_ref,
                    "controlled_dragon_on_cast": controlled_dragon_on_cast,
                    "is_copy": is_copy,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation_effect.get("source_ref") or getattr(item, "ref", "") or "")
        stage = str(continuation_effect.get("stage") or "pay_tax")
        revealed_dragon = bool(continuation_effect.get("revealed_dragon", False))
        revealed_dragon_ref = str(continuation_effect.get("revealed_dragon_ref") or "")
        controlled_dragon_on_cast = bool(continuation_effect.get("controlled_dragon_on_cast", False))
        is_copy = bool(continuation_effect.get("is_copy", False))

        if stage == "target_spell":
            legal_spells = legal_stack_spell_refs(host_or_query, exclude_ref=source_ref)
            chosen_ref = _extract_single_ref(response, "target_spell_ref")
            if not chosen_ref or (legal_spells and chosen_ref not in legal_spells):
                raise SemanticChoiceError(
                    f"{SILUMGARS_SCORN_NAME}: illegal target spell {chosen_ref!r}"
                )
            next_effect = {
                "op": self.operation,
                "controller": controller,
                "source_ref": source_ref,
                "target_spell_ref": chosen_ref,
                "revealed_dragon": revealed_dragon,
                "revealed_dragon_ref": revealed_dragon_ref,
                "controlled_dragon_on_cast": controlled_dragon_on_cast,
                "is_copy": is_copy,
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(next_effect,),
                repeat_effect=False,
            )

        target_spell_ref = str(continuation_effect.get("target_spell_ref") or "")
        decision = _extract_scalar_value(response, "pay_decision")
        if decision not in {"pay", "decline"}:
            raise SemanticChoiceError(
                f"{SILUMGARS_SCORN_NAME}: illegal payment decision {decision!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                SilumgarsScornIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_spell_ref=target_spell_ref,
                    revealed_dragon=revealed_dragon,
                    revealed_dragon_ref=revealed_dragon_ref,
                    controlled_dragon_on_cast=controlled_dragon_on_cast,
                    is_copy=is_copy,
                    target_controller_paid=(decision == "pay"),
                ),
            ),
            prepend_effects=(),
            repeat_effect=False,
        )


DRAGON_REVEAL_COUNTER_AND_SCORN_CHOICE_HANDLERS: tuple[Any, ...] = (
    ScaleguardSentinelsRevealCostHandler(),
    ScaleguardSentinelsChoiceHandler(),
    SilumgarsScornChoiceHandler(),
)

__all__ = (
    "DRAGON_REVEAL_COUNTER_AND_SCORN_CHOICE_HANDLERS",
    "ScaleguardSentinelsChoiceHandler",
    "ScaleguardSentinelsRevealCostHandler",
    "SilumgarsScornChoiceHandler",
)
