"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-323``
(``p2-b7-23``).

1. ``DraconicRoarRevealCostChoiceHandler`` — Optional additional cost: reveal a
   Dragon card from your hand as you cast Draconic Roar (CR 118.8 / CR 701.16).
2. ``DraconicRoarChoiceHandler`` — Deal 3 damage to target creature; if you
   revealed a Dragon card or controlled a Dragon as you cast this spell, deal
   3 damage to that creature's controller.
3. ``RiddleOfLightningChoiceHandler`` — Choose any target, scry 3, then reveal
   the top card of your library and deal damage equal to its mana value to that
   permanent or player (CR 115.4 / CR 202.3 / CR 701.18).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_23_runtime import (
    DRACONIC_ROAR_BONUS_DAMAGE,
    DRACONIC_ROAR_CAPABILITY,
    DRACONIC_ROAR_DAMAGE,
    DRACONIC_ROAR_HANDLER_ID,
    DRACONIC_ROAR_NAME,
    DRACONIC_ROAR_OP,
    DRACONIC_ROAR_REVEAL_CAPABILITY,
    DRACONIC_ROAR_REVEAL_HANDLER_ID,
    DRACONIC_ROAR_REVEAL_OP,
    RIDDLE_OF_LIGHTNING_CAPABILITY,
    RIDDLE_OF_LIGHTNING_HANDLER_ID,
    RIDDLE_OF_LIGHTNING_NAME,
    RIDDLE_OF_LIGHTNING_OP,
    RIDDLE_OF_LIGHTNING_SCRY_AMOUNT,
    DraconicRoarIntent,
    DraconicRoarRevealCostIntent,
    RiddleOfLightningIntent,
    draconic_roar_cast_rider,
    draconic_roar_controls_dragon,
    draconic_roar_dragon_hand_refs,
    draconic_roar_legal_creature_refs,
    riddle_legal_target_tokens,
    riddle_top_library_refs,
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


def _extract_optional_single_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            return response[0] or None
        raise SemanticChoiceError(
            f"Expected at most 1 object ref for '{field_name}', got {response!r}"
        )
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_single_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(
        f"Expected optional single object ref for '{field_name}', got {response!r}"
    )


def _extract_single_ref(response: Any, field_name: str) -> str:
    ref = _extract_optional_single_ref(response, field_name)
    if not ref:
        raise SemanticChoiceError(
            f"Expected single object ref for '{field_name}', got {response!r}"
        )
    return ref


def _extract_ref_list(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)) and all(isinstance(r, str) for r in response):
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "bottom_order", "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_ref_list(response[key], field_name)
        return ()
    raise SemanticChoiceError(
        f"Expected list of refs for '{field_name}', got {response!r}"
    )


def _extract_target_token(response: Any) -> str:
    if isinstance(response, str) and response:
        return response
    if isinstance(response, Mapping):
        for key in ("target_token", "target", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str) and val:
                return val
    raise SemanticChoiceError(f"Expected target token string, got {response!r}")


def _parse_target_token(token: str) -> tuple[str, str | None, str | None]:
    if token.startswith("player:"):
        return "player", None, token[len("player:"):]
    if token.startswith("card:"):
        return "card", token[len("card:"):], None
    raise SemanticChoiceError(f"Invalid target token format: {token!r}")


# ---------------------------------------------------------------------------
# Draconic Roar — additional cost reveal
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DraconicRoarRevealCostChoiceHandler:
    handler_id: str = DRACONIC_ROAR_REVEAL_HANDLER_ID
    operation: str = DRACONIC_ROAR_REVEAL_OP
    capability: str = DRACONIC_ROAR_REVEAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 118.8",
        "CR 400.7",
        "CR 601.2b",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (DRACONIC_ROAR_REVEAL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        controlled_on_cast = bool(
            effect["controlled_dragon_on_cast"]
            if "controlled_dragon_on_cast" in effect
            else draconic_roar_controls_dragon(host_or_query, controller)
        )

        if "revealed_dragon_ref" in effect:
            rev_ref = str(effect["revealed_dragon_ref"]) if effect["revealed_dragon_ref"] else None
            intent = DraconicRoarRevealCostIntent(
                controller=controller,
                source_ref=source_ref,
                revealed_dragon_ref=rev_ref,
                controlled_dragon_on_cast=controlled_on_cast,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="reveal_cost_already_specified"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        dragon_refs = draconic_roar_dragon_hand_refs(host_or_query, controller)
        if not dragon_refs:
            intent = DraconicRoarRevealCostIntent(
                controller=controller,
                source_ref=source_ref,
                revealed_dragon_ref=None,
                controlled_dragon_on_cast=controlled_on_cast,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_dragon_cards_in_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{DRACONIC_ROAR_NAME}: As an additional cost to cast this spell, "
                "you may reveal a Dragon card from your hand."
            ),
            choice=ObjectChoice(
                field_name="revealed_dragon_ref",
                zones=("hand",),
                legal_refs=dragon_refs,
                minimum=0,
                maximum=min(1, len(dragon_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DRACONIC_ROAR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "controlled_dragon_on_cast": controlled_on_cast,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "controlled_dragon_on_cast": controlled_on_cast,
                }
            ),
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
        controlled_on_cast = bool(effect.get("controlled_dragon_on_cast", False))
        rev_ref = _extract_optional_single_ref(response, "revealed_dragon_ref")
        if rev_ref is not None and rev_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal Dragon reveal choice for {DRACONIC_ROAR_NAME}: {rev_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                DraconicRoarRevealCostIntent(
                    controller=controller,
                    source_ref=source_ref,
                    revealed_dragon_ref=rev_ref,
                    controlled_dragon_on_cast=controlled_on_cast,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Draconic Roar — spell resolution
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DraconicRoarChoiceHandler:
    handler_id: str = DRACONIC_ROAR_HANDLER_ID
    operation: str = DRACONIC_ROAR_OP
    capability: str = DRACONIC_ROAR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 400.7",
        "CR 608.2b",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (DRACONIC_ROAR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        damage = int(effect.get("damage", DRACONIC_ROAR_DAMAGE))
        bonus_damage = int(effect.get("bonus_damage", DRACONIC_ROAR_BONUS_DAMAGE))

        rider = draconic_roar_cast_rider(host_or_query, controller, source_ref)
        revealed_dragon = bool(
            effect.get("revealed_dragon")
            or (rider.get("revealed_dragon") if rider else False)
        )
        revealed_dragon_ref = (
            str(effect["revealed_dragon_ref"])
            if effect.get("revealed_dragon_ref")
            else (rider.get("revealed_dragon_ref") if rider else None)
        )
        controlled_on_cast = bool(
            effect["controlled_dragon_on_cast"]
            if "controlled_dragon_on_cast" in effect
            else (
                rider.get("controlled_dragon_on_cast")
                if rider
                else draconic_roar_controls_dragon(host_or_query, controller)
            )
        )

        target_ref = effect.get("target_ref")
        if target_ref:
            intent = DraconicRoarIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=str(target_ref),
                revealed_dragon=revealed_dragon,
                revealed_dragon_ref=revealed_dragon_ref,
                controlled_dragon_on_cast=controlled_on_cast,
                damage=damage,
                bonus_damage=bonus_damage,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_already_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        legal_creatures = draconic_roar_legal_creature_refs(host_or_query)
        if not legal_creatures:
            intent = DraconicRoarIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=None,
                revealed_dragon=revealed_dragon,
                revealed_dragon_ref=revealed_dragon_ref,
                controlled_dragon_on_cast=controlled_on_cast,
                damage=damage,
                bonus_damage=bonus_damage,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        request = SemanticChoiceRequest(
            prompt=f"{DRACONIC_ROAR_NAME}: Choose target creature to deal {damage} damage to.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_creatures,
                minimum=1,
                maximum=min(1, len(legal_creatures)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DRACONIC_ROAR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "revealed_dragon": revealed_dragon,
                    "controlled_dragon_on_cast": controlled_on_cast,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "revealed_dragon": revealed_dragon,
                    "revealed_dragon_ref": revealed_dragon_ref,
                    "controlled_dragon_on_cast": controlled_on_cast,
                    "damage": damage,
                    "bonus_damage": bonus_damage,
                }
            ),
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
                f"Illegal creature target for {DRACONIC_ROAR_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                DraconicRoarIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    revealed_dragon=bool(effect.get("revealed_dragon", False)),
                    revealed_dragon_ref=effect.get("revealed_dragon_ref"),
                    controlled_dragon_on_cast=bool(effect.get("controlled_dragon_on_cast", False)),
                    damage=int(effect.get("damage", DRACONIC_ROAR_DAMAGE)),
                    bonus_damage=int(effect.get("bonus_damage", DRACONIC_ROAR_BONUS_DAMAGE)),
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Riddle of Lightning
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RiddleOfLightningChoiceHandler:
    handler_id: str = RIDDLE_OF_LIGHTNING_HANDLER_ID
    operation: str = RIDDLE_OF_LIGHTNING_OP
    capability: str = RIDDLE_OF_LIGHTNING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.4",
        "CR 120.3",
        "CR 202.3",
        "CR 401.4",
        "CR 608.2b",
        "CR 701.16",
        "CR 701.18",
    )
    capability_dependencies: tuple[str, ...] = (RIDDLE_OF_LIGHTNING_CAPABILITY,)

    def _resolve_target_from_effect(
        self,
        effect: Mapping[str, Any],
    ) -> tuple[str, str | None, str | None]:
        if effect.get("target_token"):
            return _parse_target_token(str(effect["target_token"]))
        target_kind = str(effect.get("target_kind") or "")
        if target_kind == "player" and effect.get("target_seat"):
            return "player", None, str(effect["target_seat"])
        if target_kind == "card" and effect.get("target_ref"):
            return "card", str(effect["target_ref"]), None
        if effect.get("target_seat"):
            return "player", None, str(effect["target_seat"])
        if effect.get("target_ref"):
            return "card", str(effect["target_ref"]), None
        return "", None, None

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        scry_amount = int(effect.get("scry_amount", RIDDLE_OF_LIGHTNING_SCRY_AMOUNT))

        target_kind, target_ref, target_seat = self._resolve_target_from_effect(effect)

        # Step 1: Choose any target if not already bound.
        if not target_kind:
            legal_tokens = riddle_legal_target_tokens(host_or_query)
            if not legal_tokens:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_targets"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(),
                )
            request = SemanticChoiceRequest(
                prompt=f"{RIDDLE_OF_LIGHTNING_NAME}: Choose any target.",
                choice=ScalarChoice(
                    field_name="target_token",
                    legal_values=legal_tokens,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RIDDLE_OF_LIGHTNING_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "step": "choose_target",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "controller": controller,
                        "source_ref": source_ref,
                        "scry_amount": scry_amount,
                        "_step": "choose_target",
                    }
                ),
            )

        # Step 2: Scry 3 (choose which top cards go to the bottom of the library).
        top_refs = riddle_top_library_refs(host_or_query, controller, scry_amount)
        if not top_refs:
            intent = RiddleOfLightningIntent(
                controller=controller,
                source_ref=source_ref,
                target_kind=target_kind,
                target_ref=target_ref,
                target_seat=target_seat,
                scry_amount=scry_amount,
                top_order=(),
                bottom_order=(),
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="library_empty"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        if "bottom_order" in effect or "top_order" in effect:
            bottom_order = tuple(str(r) for r in (effect.get("bottom_order") or ()))
            top_order = tuple(str(r) for r in (effect.get("top_order") or ()))
            intent = RiddleOfLightningIntent(
                controller=controller,
                source_ref=source_ref,
                target_kind=target_kind,
                target_ref=target_ref,
                target_seat=target_seat,
                scry_amount=scry_amount,
                top_order=top_order,
                bottom_order=bottom_order,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="scry_order_already_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{RIDDLE_OF_LIGHTNING_NAME}: Scry {len(top_refs)}. "
                "Choose any number of cards to put on the bottom of your library; "
                "the rest stay on top in any order."
            ),
            choice=ObjectChoice(
                field_name="bottom_refs",
                zones=("library",),
                legal_refs=top_refs,
                minimum=0,
                maximum=len(top_refs),
            ),
            public_context=FrozenMap(
                {
                    "card_name": RIDDLE_OF_LIGHTNING_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_kind": target_kind,
                    "target_ref": target_ref,
                    "target_seat": target_seat,
                    "scry_count": len(top_refs),
                    "step": "scry",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_kind": target_kind,
                    "target_ref": target_ref,
                    "target_seat": target_seat,
                    "scry_amount": scry_amount,
                    "_step": "scry",
                }
            ),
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
        scry_amount = int(effect.get("scry_amount", RIDDLE_OF_LIGHTNING_SCRY_AMOUNT))
        step = str(effect.get("_step") or "scry")

        if step == "choose_target":
            token = _extract_target_token(response)
            if token not in request.choice.legal_values:
                raise SemanticChoiceError(
                    f"Illegal target for {RIDDLE_OF_LIGHTNING_NAME}: {token!r}"
                )
            target_kind, target_ref, target_seat = _parse_target_token(token)
            next_effect: dict[str, Any] = {
                "op": self.operation,
                "controller": controller,
                "source_ref": source_ref,
                "target_kind": target_kind,
                "target_ref": target_ref,
                "target_seat": target_seat,
                "scry_amount": scry_amount,
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        legal_refs = request.choice.legal_refs
        bottom_refs = _extract_ref_list(response, "bottom_refs")
        if len(set(bottom_refs)) != len(bottom_refs):
            raise SemanticChoiceError(
                f"Duplicate card refs in scry bottom selection for {RIDDLE_OF_LIGHTNING_NAME}"
            )
        for ref in bottom_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal scry card ref for {RIDDLE_OF_LIGHTNING_NAME}: {ref!r}"
                )

        bottom_set = set(bottom_refs)
        default_top = tuple(r for r in legal_refs if r not in bottom_set)
        top_order = default_top
        if isinstance(response, Mapping) and "top_order" in response:
            raw_top = response.get("top_order")
            if isinstance(raw_top, (list, tuple)) and all(isinstance(r, str) for r in raw_top):
                cand_top = tuple(raw_top)
                if set(cand_top) != set(default_top) or len(cand_top) != len(default_top):
                    raise SemanticChoiceError(
                        f"Illegal scry top_order for {RIDDLE_OF_LIGHTNING_NAME}: {raw_top!r}"
                    )
                top_order = cand_top

        target_kind = str(effect.get("target_kind") or "")
        target_ref = effect.get("target_ref")
        target_seat = effect.get("target_seat")
        return SemanticChoiceCompletion(
            intents=(
                RiddleOfLightningIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_kind=target_kind,
                    target_ref=str(target_ref) if target_ref else None,
                    target_seat=str(target_seat) if target_seat else None,
                    scry_amount=scry_amount,
                    top_order=top_order,
                    bottom_order=bottom_refs,
                ),
            ),
        )


P2_B7_23_CHOICE_HANDLERS = (
    DraconicRoarRevealCostChoiceHandler(),
    DraconicRoarChoiceHandler(),
    RiddleOfLightningChoiceHandler(),
)
