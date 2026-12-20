"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-178``
(``p2-b4-58``).

1. ``LashOutChoiceHandler`` — Deals 3 damage to target creature, clashes with
   an opponent (CR 701.29), and if the caster wins, deals 3 damage to that
   creature's controller (CR 608.2h).
2. ``MartyrsBondChoiceHandler`` — Mandatory leaves-the-battlefield trigger
   (CR 603.10a): each opponent in APNAP order sacrifices a permanent of their
   choice sharing at least one card type with the permanent that went to the
   graveyard from the battlefield.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..semantic_runtime.p2_b4_58_runtime import (
    LASH_OUT_CAPABILITY,
    LASH_OUT_HANDLER_ID,
    LASH_OUT_NAME,
    LASH_OUT_OP,
    MARTYRS_BOND_CAPABILITY,
    MARTYRS_BOND_HANDLER_ID,
    MARTYRS_BOND_NAME,
    MARTYRS_BOND_OP,
    LashOutIntent,
    MartyrsBondIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)


def _resolve_source_ids(effect: Mapping[str, Any], context: Any) -> tuple[str, str]:
    source_ref = str(effect.get("_source_ref") or "")
    source_oid = str(effect.get("_source_object_id") or "")
    if source_ref and not source_oid:
        card = _card_by_object_id_or_ref(context, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    elif source_oid and not source_ref:
        card = _card_by_object_id_or_ref(context, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    return source_oid, source_ref


def _resolve_actor(effect: Mapping[str, Any], context: Any) -> str:
    actor = str(effect.get("_actor") or effect.get("player") or getattr(context, "actor", "") or "")
    if actor == "$controller":
        return str(getattr(context, "actor", "") or "")
    return actor


def _normalize_opponent_sacrifices(raw: Any) -> tuple[tuple[str, str], ...]:
    if not raw:
        return ()
    if isinstance(raw, Mapping):
        return tuple((str(k), str(v)) for k, v in raw.items() if k and v)
    pairs: list[tuple[str, str]] = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                pairs.append((str(item[0]), str(item[1])))
    return tuple(pairs)


# ---------------------------------------------------------------------------
# 1. Lash Out — 3 damage to target creature, clash, conditional 3 to controller
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LashOutChoiceHandler:
    operation: str = LASH_OUT_OP
    handler_id: str = LASH_OUT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.damage_clash_controller_damage"
    rule_references: tuple[str, ...] = (
        "120.3",
        "608.2b",
        "608.2h",
        "701.29",
    )
    capability_dependencies: tuple[str, ...] = (LASH_OUT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_58_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "target_ref",
        "opponent_seat",
        "controller_put_on",
        "opponent_put_on",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_ref",
        "opponent_seat",
    )
    mutation_path: tuple[str, ...] = ("cards.marked_damage", "players.life", "players.zones", "players.stats")
    replay_fixture: str = "lash_out_clash"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_178",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_58_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_58_version for {LASH_OUT_NAME}")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        target_ref = str(effect.get("target_ref") or "")
        opponent_seat = str(effect.get("opponent_seat") or "")
        controller_put_on = str(effect.get("controller_put_on") or "top")
        opponent_put_on = str(effect.get("opponent_put_on") or "top")
        turn_seq = _current_turn_sequence(context)
        intent = LashOutIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            opponent_seat=opponent_seat,
            controller_put_on=controller_put_on,
            opponent_put_on=opponent_put_on,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="lash_out_resolve",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        target_ref = str(effect.get("target_ref") or "")
        opponent_seat = str(effect.get("opponent_seat") or "")
        controller_put_on = str(effect.get("controller_put_on") or "top")
        opponent_put_on = str(effect.get("opponent_put_on") or "top")
        if isinstance(response, Mapping):
            if response.get("opponent_seat"):
                opponent_seat = str(response["opponent_seat"])
            if response.get("controller_put_on"):
                controller_put_on = str(response["controller_put_on"])
            if response.get("opponent_put_on"):
                opponent_put_on = str(response["opponent_put_on"])
        turn_seq = _current_turn_sequence(context)
        intent = LashOutIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            opponent_seat=opponent_seat,
            controller_put_on=controller_put_on,
            opponent_put_on=opponent_put_on,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Martyr's Bond — LTB trigger, each opponent sacrifices shared card type
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MartyrsBondChoiceHandler:
    operation: str = MARTYRS_BOND_OP
    handler_id: str = MARTYRS_BOND_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.ltb_each_opponent_sacrifice_shared_type"
    rule_references: tuple[str, ...] = (
        "101.4",
        "300.1",
        "400.7",
        "603.2",
        "603.10a",
        "701.17",
    )
    capability_dependencies: tuple[str, ...] = (MARTYRS_BOND_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_58_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "dying_object_id",
        "dying_ref",
        "shared_types",
        "opponent_sacrifices",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "dying_ref",
        "shared_types",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "players.stats")
    replay_fixture: str = "martyrs_bond_ltb"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_178",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_58_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_58_version for {MARTYRS_BOND_NAME}")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        dying_oid = str(effect.get("dying_object_id") or "")
        dying_ref = str(effect.get("dying_ref") or "")
        raw_types = effect.get("shared_types") or ()
        shared_types = tuple(str(t).lower() for t in raw_types)
        opponent_sacrifices = _normalize_opponent_sacrifices(effect.get("opponent_sacrifices"))
        turn_seq = _current_turn_sequence(context)
        intent = MartyrsBondIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            dying_ref=dying_ref,
            dying_object_id=dying_oid,
            shared_types=shared_types,
            opponent_sacrifices=opponent_sacrifices,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="martyrs_bond_mandatory_trigger",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        dying_oid = str(effect.get("dying_object_id") or "")
        dying_ref = str(effect.get("dying_ref") or "")
        raw_types = effect.get("shared_types") or ()
        shared_types = tuple(str(t).lower() for t in raw_types)
        opponent_sacrifices = _normalize_opponent_sacrifices(effect.get("opponent_sacrifices"))
        if isinstance(response, Mapping) and response.get("opponent_sacrifices") is not None:
            opponent_sacrifices = _normalize_opponent_sacrifices(response["opponent_sacrifices"])
        turn_seq = _current_turn_sequence(context)
        intent = MartyrsBondIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            dying_ref=dying_ref,
            dying_object_id=dying_oid,
            shared_types=shared_types,
            opponent_sacrifices=opponent_sacrifices,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_58_CHOICE_HANDLERS = (
    LashOutChoiceHandler(),
    MartyrsBondChoiceHandler(),
)

__all__ = [
    "LashOutChoiceHandler",
    "MartyrsBondChoiceHandler",
    "P2_B4_58_CHOICE_HANDLERS",
]
