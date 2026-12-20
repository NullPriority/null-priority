"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-336``
(``p2-b7-36``).

1. ``BurningTreeShamanChoiceHandler`` — Whenever a player activates a non-mana
   ability, Burning-Tree Shaman deals 1 damage to that player (auto-continue).
2. ``JaggedPoppetDealtDamageChoiceHandler`` — Whenever Jagged Poppet is dealt
   damage, its controller discards that many cards (auto-continue when hand size
   <= damage, otherwise interactive ``ObjectChoice``).
3. ``JaggedPoppetHellbentChoiceHandler`` — Hellbent intervening-if combat damage
   trigger: if controller has no cards in hand, the damaged player discards
   cards equal to the damage (auto-continue when not met or hand size <=
   damage, otherwise interactive ``ObjectChoice``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_36_runtime import (
    BURNING_TREE_SHAMAN_CAPABILITY,
    BURNING_TREE_SHAMAN_HANDLER_ID,
    BURNING_TREE_SHAMAN_NAME,
    BURNING_TREE_SHAMAN_OP,
    JAGGED_POPPET_DEALT_DAMAGE_CAPABILITY,
    JAGGED_POPPET_DEALT_DAMAGE_HANDLER_ID,
    JAGGED_POPPET_DEALT_DAMAGE_OP,
    JAGGED_POPPET_HELLBENT_CAPABILITY,
    JAGGED_POPPET_HELLBENT_HANDLER_ID,
    JAGGED_POPPET_HELLBENT_OP,
    JAGGED_POPPET_NAME,
    BurningTreeShamanDamageIntent,
    JaggedPoppetDealtDamageDiscardIntent,
    JaggedPoppetHellbentDiscardIntent,
    _coerce_non_negative_int,
    is_hellbent,
    is_non_mana_ability_activation,
    player_hand_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_discard_refs(response: Any) -> tuple[str, ...]:
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for entry in response:
            if not isinstance(entry, str) or not entry:
                raise SemanticChoiceError(
                    f"Expected card ref string in discard selection for '{JAGGED_POPPET_NAME}', got {entry!r}"
                )
            out.append(entry)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in ("discard_refs", "refs", "selected_refs", "value", "choice"):
            if key in response:
                return _extract_discard_refs(response[key])
    raise SemanticChoiceError(
        f"Expected discard refs for '{JAGGED_POPPET_NAME}', got {response!r}"
    )


def _validate_discard_selection(
    selected: tuple[str, ...],
    legal_refs: tuple[str, ...],
    required_count: int,
    label: str,
) -> tuple[str, ...]:
    if len(selected) != required_count:
        raise SemanticChoiceError(
            f"{label}: expected exactly {required_count} card(s) to discard, got {len(selected)}"
        )
    if len(set(selected)) != len(selected):
        raise SemanticChoiceError(
            f"{label}: duplicate card refs in discard selection {selected!r}"
        )
    legal_set = set(legal_refs)
    illegal = [ref for ref in selected if ref not in legal_set]
    if illegal:
        raise SemanticChoiceError(
            f"{label}: illegal card ref(s) in discard selection: {illegal!r}"
        )
    return selected


@dataclass(frozen=True)
class BurningTreeShamanChoiceHandler:
    handler_id: str = BURNING_TREE_SHAMAN_HANDLER_ID
    operation: str = BURNING_TREE_SHAMAN_OP
    capability: str = BURNING_TREE_SHAMAN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3a",
        "CR 602.1",
        "CR 603.2",
        "CR 605.1a",
    )
    capability_dependencies: tuple[str, ...] = (BURNING_TREE_SHAMAN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        activating_player = str(effect.get("activating_player") or "")
        non_mana = is_non_mana_ability_activation(effect)
        if not non_mana:
            reason = "burning_tree_shaman_mana_ability_ignored"
        elif not activating_player:
            reason = "burning_tree_shaman_missing_activating_player"
        else:
            reason = "burning_tree_shaman_deal_1_damage"
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason=reason),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                BurningTreeShamanDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    activating_player=activating_player,
                    is_mana_ability=not non_mana,
                    damage_amount=1,
                ),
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
        raise SemanticChoiceError(
            f"{BURNING_TREE_SHAMAN_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class JaggedPoppetDealtDamageChoiceHandler:
    handler_id: str = JAGGED_POPPET_DEALT_DAMAGE_HANDLER_ID
    operation: str = JAGGED_POPPET_DEALT_DAMAGE_OP
    capability: str = JAGGED_POPPET_DEALT_DAMAGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 609.3",
        "CR 701.8a",
    )
    capability_dependencies: tuple[str, ...] = (JAGGED_POPPET_DEALT_DAMAGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        damage_amount = _coerce_non_negative_int(effect.get("damage_amount", 0))
        hand_refs = player_hand_refs(host_or_query, controller)

        if damage_amount <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_no_damage"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetDealtDamageDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damage_amount=damage_amount,
                        discard_refs=(),
                    ),
                ),
            )

        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_hand_empty"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetDealtDamageDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damage_amount=damage_amount,
                        discard_refs=(),
                    ),
                ),
            )

        if len(hand_refs) <= damage_amount:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_discard_entire_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetDealtDamageDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damage_amount=damage_amount,
                        discard_refs=hand_refs,
                    ),
                ),
            )

        required = min(damage_amount, len(hand_refs))
        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["damage_amount"] = damage_amount
        continuation["legal_refs"] = hand_refs
        continuation["required_count"] = required

        request = SemanticChoiceRequest(
            prompt=(
                f"{JAGGED_POPPET_NAME}: Choose {required} card(s) from your hand to discard."
            ),
            choice=ObjectChoice(
                field_name="discard_refs",
                legal_refs=hand_refs,
                zones=("hand",),
                minimum=required,
                maximum=min(required, len(hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": JAGGED_POPPET_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage_amount": damage_amount,
                    "required_count": required,
                }
            ),
        )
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
        damage_amount = _coerce_non_negative_int(effect.get("damage_amount", 0))
        legal_refs = tuple(effect.get("legal_refs") or player_hand_refs(host_or_query, controller))
        required = min(damage_amount, len(legal_refs))
        selected = _validate_discard_selection(
            _extract_discard_refs(response),
            legal_refs,
            required,
            JAGGED_POPPET_NAME,
        )
        return SemanticChoiceCompletion(
            intents=(
                JaggedPoppetDealtDamageDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    damage_amount=damage_amount,
                    discard_refs=selected,
                ),
            ),
        )


@dataclass(frozen=True)
class JaggedPoppetHellbentChoiceHandler:
    handler_id: str = JAGGED_POPPET_HELLBENT_HANDLER_ID
    operation: str = JAGGED_POPPET_HELLBENT_OP
    capability: str = JAGGED_POPPET_HELLBENT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 603.4",
        "CR 609.3",
        "CR 701.8a",
    )
    capability_dependencies: tuple[str, ...] = (JAGGED_POPPET_HELLBENT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        damaged_player = str(effect.get("damaged_player") or "")
        damage_amount = _coerce_non_negative_int(effect.get("damage_amount", 0))
        is_combat_damage = bool(effect.get("is_combat_damage", True))

        if not is_combat_damage:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_hellbent_not_combat_damage"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetHellbentDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        damage_amount=damage_amount,
                        discard_refs=(),
                        is_combat_damage=False,
                    ),
                ),
            )

        if not damaged_player or damage_amount <= 0 or not is_hellbent(host_or_query, controller):
            if not damaged_player:
                reason = "jagged_poppet_hellbent_missing_damaged_player"
            elif damage_amount <= 0:
                reason = "jagged_poppet_hellbent_no_damage"
            else:
                reason = "jagged_poppet_hellbent_not_met"
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason=reason),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetHellbentDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        damage_amount=damage_amount,
                        discard_refs=(),
                        is_combat_damage=is_combat_damage,
                    ),
                ),
            )

        target_hand_refs = player_hand_refs(host_or_query, damaged_player)
        if not target_hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_hellbent_target_hand_empty"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetHellbentDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        damage_amount=damage_amount,
                        discard_refs=(),
                        is_combat_damage=is_combat_damage,
                    ),
                ),
            )

        if len(target_hand_refs) <= damage_amount:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="jagged_poppet_hellbent_discard_entire_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    JaggedPoppetHellbentDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        damage_amount=damage_amount,
                        discard_refs=target_hand_refs,
                        is_combat_damage=is_combat_damage,
                    ),
                ),
            )

        required = min(damage_amount, len(target_hand_refs))
        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["damaged_player"] = damaged_player
        continuation["damage_amount"] = damage_amount
        continuation["is_combat_damage"] = is_combat_damage
        continuation["legal_refs"] = target_hand_refs
        continuation["required_count"] = required

        request = SemanticChoiceRequest(
            prompt=(
                f"{JAGGED_POPPET_NAME} (Hellbent): {damaged_player} must choose "
                f"{required} card(s) from hand to discard."
            ),
            choice=ObjectChoice(
                field_name="discard_refs",
                legal_refs=target_hand_refs,
                zones=("hand",),
                minimum=required,
                maximum=min(required, len(target_hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": JAGGED_POPPET_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "damaged_player": damaged_player,
                    "source_ref": source_ref,
                    "damage_amount": damage_amount,
                    "required_count": required,
                }
            ),
        )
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
        damaged_player = str(effect.get("damaged_player") or "")
        damage_amount = _coerce_non_negative_int(effect.get("damage_amount", 0))
        is_combat_damage = bool(effect.get("is_combat_damage", True))
        legal_refs = tuple(
            effect.get("legal_refs") or player_hand_refs(host_or_query, damaged_player)
        )
        required = min(damage_amount, len(legal_refs))
        selected = _validate_discard_selection(
            _extract_discard_refs(response),
            legal_refs,
            required,
            f"{JAGGED_POPPET_NAME} (Hellbent)",
        )
        return SemanticChoiceCompletion(
            intents=(
                JaggedPoppetHellbentDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    damaged_player=damaged_player,
                    damage_amount=damage_amount,
                    discard_refs=selected,
                    is_combat_damage=is_combat_damage,
                ),
            ),
        )


P2_B7_36_CHOICE_HANDLERS = (
    BurningTreeShamanChoiceHandler(),
    JaggedPoppetDealtDamageChoiceHandler(),
    JaggedPoppetHellbentChoiceHandler(),
)
