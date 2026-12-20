"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-177``
(``p2-b4-57``).

1. ``AllianceOfArmsChoiceHandler`` — Join forces sequential mana payment
   choice starting with the spell's controller in APNAP order across all
   players still in the game. Supports both pre-supplied ``payments`` maps
   and interactive sequential ``ScalarChoice`` prompts; emits
   ``AllianceOfArmsIntent`` once all players have decided.
2. ``DeathMutationChoiceHandler`` — Prompts controller via ``ObjectChoice``
   for a nonblack creature on the battlefield (or auto-continues with a
   pre-supplied target so resolution-time CR 608.2b legality re-checks can
   fizzle cleanly with 0 tokens).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_57_runtime import (
    ALLIANCE_OF_ARMS_CAPABILITY,
    ALLIANCE_OF_ARMS_HANDLER_ID,
    ALLIANCE_OF_ARMS_NAME,
    ALLIANCE_OF_ARMS_OP,
    AllianceOfArmsIntent,
    DEATH_MUTATION_CAPABILITY,
    DEATH_MUTATION_HANDLER_ID,
    DEATH_MUTATION_NAME,
    DEATH_MUTATION_OP,
    DeathMutationIntent,
    _available_mana_in_pool,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    join_forces_turn_order,
    legal_targets_for_death_mutation,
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
    actor = str(
        effect.get("_actor")
        or effect.get("player")
        or getattr(context, "actor", "")
        or ""
    )
    if actor == "$controller":
        return str(getattr(context, "actor", "") or "")
    return actor


def _extract_nonneg_int(response: Any, field_name: str = "amount") -> int:
    if response is None:
        return 0
    if isinstance(response, bool):
        raise SemanticChoiceError(f"Boolean is not a valid {field_name}")
    if isinstance(response, int):
        if response < 0:
            raise SemanticChoiceError(f"{field_name} must be non-negative")
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "mana", "paid"):
            if key in response:
                return _extract_nonneg_int(response[key], field_name)
        return 0
    raise SemanticChoiceError(
        f"Unsupported {field_name} response: {type(response).__name__}"
    )


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "chosen_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _normalize_payments_pairs(raw: Any) -> tuple[tuple[str, int], ...]:
    if raw is None:
        return ()
    if isinstance(raw, Mapping):
        return tuple((str(k), max(0, int(v))) for k, v in raw.items())
    if isinstance(raw, (list, tuple)):
        out: list[tuple[str, int]] = []
        for entry in raw:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                out.append((str(entry[0]), max(0, int(entry[1]))))
            elif isinstance(entry, Mapping) and "player" in entry:
                out.append((str(entry["player"]), max(0, int(entry.get("amount", 0)))))
        return tuple(out)
    raise SemanticChoiceError(f"Unsupported payments format: {type(raw).__name__}")


# ---------------------------------------------------------------------------
# 1. Alliance of Arms — join forces sequential payment
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AllianceOfArmsChoiceHandler:
    operation: str = ALLIANCE_OF_ARMS_OP
    handler_id: str = ALLIANCE_OF_ARMS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.join_forces_create_tokens"
    rule_references: tuple[str, ...] = (
        "101.4",
        "111.1",
        "207.2c",
        "608.2",
    )
    capability_dependencies: tuple[str, ...] = (ALLIANCE_OF_ARMS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_57_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "player",
        "join_forces_order",
        "join_forces_index",
        "paid_entries",
        "enforce_mana_pool",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "paying_player",
        "total_paid_so_far",
        "paid_entries",
    )
    mutation_path: tuple[str, ...] = (
        "cards",
        "players.zones.battlefield",
        "players.mana_pool",
        "players.stats",
    )
    replay_fixture: str = "alliance_of_arms_join_forces"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_177",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_57_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_57_version for {ALLIANCE_OF_ARMS_NAME}"
            )
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)
        enforce_pool = bool(effect.get("enforce_mana_pool", False))

        if "payments" in effect:
            pairs = _normalize_payments_pairs(effect.get("payments"))
            intent = AllianceOfArmsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                payments=pairs,
                enforce_mana_pool=enforce_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_join_forces_payments",
                    prepend_effects=(),
                ),
            )

        raw_order = effect.get("join_forces_order")
        if raw_order:
            order = tuple(str(s) for s in raw_order)
        else:
            order = join_forces_turn_order(context, actor)

        if not order:
            intent = AllianceOfArmsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                payments=(),
                enforce_mana_pool=enforce_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_in_game_players",
                    prepend_effects=(),
                ),
            )

        idx = int(effect.get("join_forces_index", 0) or 0)
        paid_entries = _normalize_payments_pairs(effect.get("paid_entries"))
        if idx >= len(order):
            intent = AllianceOfArmsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                payments=paid_entries,
                enforce_mana_pool=enforce_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="join_forces_complete",
                    prepend_effects=(),
                ),
            )

        paying_player = order[idx]
        state = getattr(context, "state", context)
        pstate = (getattr(state, "players", None) or {}).get(paying_player)
        avail = _available_mana_in_pool(pstate) if pstate is not None else None
        maximum = avail if (avail is not None and (avail > 0 or enforce_pool)) else 20
        total_so_far = sum(amt for _, amt in paid_entries)

        choice = ScalarChoice(
            field_name="amount",
            value_type="integer",
            minimum=0,
            maximum=max(0, maximum),
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{ALLIANCE_OF_ARMS_NAME} (Join forces): {paying_player} may "
                f"pay any amount of mana (total paid so far: {total_so_far})."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": ALLIANCE_OF_ARMS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "paying_player": paying_player,
                    "total_paid_so_far": total_so_far,
                    "paid_entries": tuple(
                        FrozenMap({"player": s, "amount": a})
                        for s, a in paid_entries
                    ),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ALLIANCE_OF_ARMS_OP,
                    "p2_b4_57_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "player": actor,
                    "join_forces_order": order,
                    "join_forces_index": idx,
                    "paid_entries": tuple(
                        FrozenMap({"player": s, "amount": a})
                        for s, a in paid_entries
                    ),
                    "enforce_mana_pool": enforce_pool,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)
        enforce_pool = bool(effect.get("enforce_mana_pool", False))
        order = tuple(str(s) for s in (effect.get("join_forces_order") or ()))
        idx = int(effect.get("join_forces_index", 0) or 0)
        paid_entries = list(_normalize_payments_pairs(effect.get("paid_entries")))

        amount = _extract_nonneg_int(response, "amount")
        if idx < len(order):
            paid_entries.append((order[idx], amount))
        next_idx = idx + 1

        if next_idx < len(order):
            next_effect = FrozenMap(
                {
                    "op": ALLIANCE_OF_ARMS_OP,
                    "p2_b4_57_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "player": actor,
                    "join_forces_order": order,
                    "join_forces_index": next_idx,
                    "paid_entries": tuple(
                        FrozenMap({"player": s, "amount": a})
                        for s, a in paid_entries
                    ),
                    "enforce_mana_pool": enforce_pool,
                }
            )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(next_effect,),
            )

        intent = AllianceOfArmsIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            payments=tuple(paid_entries),
            enforce_mana_pool=enforce_pool,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Death Mutation — destroy nonblack creature (no regen), create Saprolings
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DeathMutationChoiceHandler:
    operation: str = DEATH_MUTATION_OP
    handler_id: str = DEATH_MUTATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.destroy_nonblack_no_regen_create_tokens"
    rule_references: tuple[str, ...] = (
        "111.1",
        "115.1a",
        "202.3",
        "608.2b",
        "608.2h",
        "701.7",
        "701.15",
        "702.12b",
    )
    capability_dependencies: tuple[str, ...] = (DEATH_MUTATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_57_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "target_ref",
        "target_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards",
        "cards.zone",
        "players.zones.battlefield",
        "players.zones.graveyard",
        "players.stats",
    )
    replay_fixture: str = "death_mutation_destroy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_177",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_57_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_57_version for {DEATH_MUTATION_NAME}"
            )
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)

        if (
            "target_ref" in effect
            or "target_object_id" in effect
            or "chosen_ref" in effect
        ):
            target_ref = str(
                effect.get("target_ref") or effect.get("chosen_ref") or ""
            )
            target_oid = str(effect.get("target_object_id") or "")
            if target_ref and not target_oid:
                tcard = _card_by_object_id_or_ref(context, target_ref)
                if tcard is not None:
                    target_oid = str(getattr(tcard, "object_id", "") or "")
            elif target_oid and not target_ref:
                tcard = _card_by_object_id_or_ref(context, target_oid)
                if tcard is not None:
                    target_ref = str(getattr(tcard, "ref", "") or "")
            intent = DeathMutationIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                target_object_id=target_oid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_death_mutation_target",
                    prepend_effects=(),
                ),
            )

        legal = legal_targets_for_death_mutation(context, actor)
        if not legal:
            intent = DeathMutationIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref="",
                target_object_id="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_nonblack_creatures",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=legal,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{DEATH_MUTATION_NAME}: Choose target nonblack creature to "
                "destroy (it can't be regenerated)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": DEATH_MUTATION_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DEATH_MUTATION_OP,
                    "p2_b4_57_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if not target_ref:
            raise SemanticChoiceError(
                f"{DEATH_MUTATION_NAME} requires a target nonblack creature"
            )
        legal = legal_targets_for_death_mutation(context, actor)
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {DEATH_MUTATION_NAME}: {target_ref}"
            )
        target_oid = ""
        tcard = _card_by_object_id_or_ref(context, target_ref)
        if tcard is not None:
            target_oid = str(getattr(tcard, "object_id", "") or "")
        intent = DeathMutationIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            target_object_id=target_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_57_CHOICE_HANDLERS = (
    AllianceOfArmsChoiceHandler(),
    DeathMutationChoiceHandler(),
)

__all__ = [
    "AllianceOfArmsChoiceHandler",
    "DeathMutationChoiceHandler",
    "P2_B4_57_CHOICE_HANDLERS",
]
