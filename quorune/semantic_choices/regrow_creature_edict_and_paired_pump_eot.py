"""Semantic choice handlers for Grave Exchange (return target creature card
from your graveyard to your hand; target player sacrifices a creature of their
choice) and Joint Assault (target creature gets +2/+2 until end of turn; if it's
paired with a creature, that creature also gets +2/+2 until end of turn).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.regrow_creature_edict_and_paired_pump_eot import (
    GRAVE_EXCHANGE_CAPABILITY,
    GRAVE_EXCHANGE_HANDLER_ID,
    GRAVE_EXCHANGE_NAME,
    GRAVE_EXCHANGE_OP,
    JOINT_ASSAULT_CAPABILITY,
    JOINT_ASSAULT_HANDLER_ID,
    JOINT_ASSAULT_NAME,
    JOINT_ASSAULT_OP,
    JOINT_ASSAULT_POWER_DELTA,
    JOINT_ASSAULT_TOUGHNESS_DELTA,
    GraveExchangeIntent,
    JointAssaultIntent,
    is_grave_exchange_card_target_legal,
    is_grave_exchange_player_target_legal,
    is_joint_assault_target_legal,
    legal_player_creature_refs,
    paired_partner_ref,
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
    """Extract a single object ref from common response shapes."""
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
        return ""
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
# Grave Exchange
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GraveExchangeChoiceHandler:
    """Choice handler for Grave Exchange:

    - Validates both targets independently on resolution (CR 608.2b).
    - If both targets are illegal, auto-continues with fizzle intent.
    - If only the graveyard card target is legal, auto-continues to return it.
    - If the target player is legal and controls creatures, prompts that player
      to choose a creature to sacrifice.
    - If the target player controls no creatures, auto-continues (no sacrifice).
    """

    handler_id: str = GRAVE_EXCHANGE_HANDLER_ID
    operation: str = GRAVE_EXCHANGE_OP
    capability: str = GRAVE_EXCHANGE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 601.2c",
        "CR 608.2b",
        "CR 609.3",
        "CR 701.17a",
        "CR 701.21a",
    )
    capability_dependencies: tuple[str, ...] = (GRAVE_EXCHANGE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = getattr(item, "targets", ()) or ()
        gy_ref = str(
            effect.get("graveyard_card_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        target_player = str(
            effect.get("target_player")
            or (targets[1] if len(targets) >= 2 else "")
            or ""
        )
        turn_seq = _optional_int(effect.get("turn_sequence"))

        card_legal = is_grave_exchange_card_target_legal(
            host_or_query, controller, gy_ref
        )
        player_legal = is_grave_exchange_player_target_legal(
            host_or_query, target_player
        )

        # Both targets illegal -> fizzle (no prompt).
        if not card_legal and not player_legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GRAVE_EXCHANGE_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "graveyard_card_ref": gy_ref,
                        "target_player": target_player,
                        "card_legal": False,
                        "player_legal": False,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(
                    GraveExchangeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        graveyard_card_ref=gy_ref,
                        target_player=target_player,
                        sacrifice_ref="",
                        card_legal=False,
                        player_legal=False,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="both_targets_illegal_fizzle",
                ),
            )

        # Target player illegal -> only return graveyard card (no prompt).
        if not player_legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GRAVE_EXCHANGE_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "graveyard_card_ref": gy_ref,
                        "target_player": target_player,
                        "card_legal": True,
                        "player_legal": False,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(
                    GraveExchangeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        graveyard_card_ref=gy_ref,
                        target_player=target_player,
                        sacrifice_ref="",
                        card_legal=True,
                        player_legal=False,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="target_player_illegal_regrow_only",
                ),
            )

        legal_creatures = legal_player_creature_refs(host_or_query, target_player)
        # Target player controls no creatures -> auto-continue with empty sacrifice.
        if not legal_creatures:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GRAVE_EXCHANGE_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "graveyard_card_ref": gy_ref,
                        "target_player": target_player,
                        "card_legal": card_legal,
                        "player_legal": True,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(
                    GraveExchangeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        graveyard_card_ref=gy_ref,
                        target_player=target_player,
                        sacrifice_ref="",
                        card_legal=card_legal,
                        player_legal=True,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="target_player_controls_no_creatures",
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{GRAVE_EXCHANGE_NAME}: Choose a creature you control to sacrifice.",
            choice=ObjectChoice(
                field_name="sacrifice_ref",
                legal_refs=legal_creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                visibility="public",
            ),
            public_context=FrozenMap(
                {
                    "card_name": GRAVE_EXCHANGE_NAME,
                    "source_ref": source_ref,
                    "controller": controller,
                    "target_player": target_player,
                    "graveyard_card_ref": gy_ref,
                    "card_legal": card_legal,
                    "player_legal": True,
                }
            ),
            simultaneous_actors=(target_player,),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": GRAVE_EXCHANGE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "graveyard_card_ref": gy_ref,
                    "target_player": target_player,
                    "card_legal": card_legal,
                    "player_legal": True,
                    "legal_refs": legal_creatures,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        gy_ref = str(continuation_effect.get("graveyard_card_ref") or "")
        target_player = str(continuation_effect.get("target_player") or "")
        card_legal = bool(continuation_effect.get("card_legal", False))
        player_legal = bool(continuation_effect.get("player_legal", False))
        turn_seq = _optional_int(continuation_effect.get("turn_sequence"))

        if actor is not None and target_player and str(actor) != target_player:
            raise SemanticChoiceError(
                f"{GRAVE_EXCHANGE_NAME}: only target player {target_player!r} may choose the sacrifice, got {actor!r}"
            )

        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
        )
        if not legal_refs:
            legal_refs = legal_player_creature_refs(host_or_query, target_player)

        chosen_ref = _extract_single_ref(response, "sacrifice_ref")
        if not chosen_ref or chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{GRAVE_EXCHANGE_NAME}: illegal sacrifice choice {chosen_ref!r}"
            )

        return SemanticChoiceCompletion(
            intents=(
                GraveExchangeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    graveyard_card_ref=gy_ref,
                    target_player=target_player,
                    sacrifice_ref=chosen_ref,
                    card_legal=card_legal,
                    player_legal=player_legal,
                    turn_sequence=turn_seq,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Joint Assault
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class JointAssaultChoiceHandler:
    """Choice handler for Joint Assault:

    - Targets exactly one creature; if illegal on resolution, fizzles and
      neither creature gets +2/+2 (CR 608.2b).
    - Checks whether the target creature is paired ONLY at resolution time
      (CR 608.2h): later unpairing does not remove the bonus and later pairing
      does not grant it to the new partner.
    """

    handler_id: str = JOINT_ASSAULT_HANDLER_ID
    operation: str = JOINT_ASSAULT_OP
    capability: str = JOINT_ASSAULT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 514.2",
        "CR 608.2b",
        "CR 608.2h",
        "CR 702.95",
    )
    capability_dependencies: tuple[str, ...] = (JOINT_ASSAULT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = getattr(item, "targets", ()) or ()
        target_ref = str(
            effect.get("target_ref")
            or (targets[0] if len(targets) >= 1 else "")
            or ""
        )
        power_delta = int(effect.get("power_delta", JOINT_ASSAULT_POWER_DELTA))
        toughness_delta = int(effect.get("toughness_delta", JOINT_ASSAULT_TOUGHNESS_DELTA))
        turn_seq = _optional_int(effect.get("turn_sequence"))

        target_legal = is_joint_assault_target_legal(host_or_query, target_ref)
        partner_ref = ""
        if target_legal:
            target_card = _card_by_ref(host_or_query, target_ref)
            if target_card is not None:
                partner_ref = paired_partner_ref(host_or_query, target_card)

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": JOINT_ASSAULT_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "partner_ref": partner_ref,
                    "power_delta": power_delta,
                    "toughness_delta": toughness_delta,
                    "target_legal": target_legal,
                    "turn_sequence": turn_seq,
                }
            ),
            preparation_intents=(
                JointAssaultIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    partner_ref=partner_ref,
                    power_delta=power_delta,
                    toughness_delta=toughness_delta,
                    target_legal=target_legal,
                    turn_sequence=turn_seq,
                ),
            ),
            auto_continue=AutoContinue(
                reason="joint_assault_no_choice_required",
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{JOINT_ASSAULT_NAME} does not require an interactive choice on resolution."
        )


REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_CHOICE_HANDLERS: tuple[Any, ...] = (
    GraveExchangeChoiceHandler(),
    JointAssaultChoiceHandler(),
)

__all__ = [
    "REGROW_CREATURE_EDICT_AND_PAIRED_PUMP_EOT_CHOICE_HANDLERS",
    "GraveExchangeChoiceHandler",
    "JointAssaultChoiceHandler",
]
