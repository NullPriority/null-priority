"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-179``
(``p2-b4-59``).

1. ``NemesisTrapAltCostChoiceHandler`` — Auto-continues with
   ``NemesisTrapAltCostIntent`` checking whether a white creature is attacking
   so ``{B}{B}`` may be paid instead of ``{4}{B}{B}`` (CR 118.9, 601.2b/f).
2. ``NemesisTrapResolveChoiceHandler`` — Prompts via ``ObjectChoice`` for a
   legal attacking creature target (or auto-continues if pre-supplied or no
   legal target exists) and resolves exile + token copy + delayed end-step
   exile registration (CR 115.1, 400.7, 603.7, 608.2b, 707.2, 707.7).
3. ``NemesisTrapDelayedExileChoiceHandler`` — Auto-continues with
   ``NemesisTrapDelayedExileIntent`` exiling the Nemesis Trap token at the
   beginning of the next end step if it is still the same object (CR 400.7).
4. ``PollenLullabyChoiceHandler`` — Auto-continues with
   ``PollenLullabyIntent`` installing the combat damage prevention shield,
   resolving the clash (CR 701.23), and locking creatures controlled by the
   chosen opponent on a clash win (CR 502.3, 611.2b).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_59_runtime import (
    NEMESIS_TRAP_ALT_COST_CAPABILITY,
    NEMESIS_TRAP_ALT_COST_HANDLER_ID,
    NEMESIS_TRAP_ALT_COST_OP,
    NEMESIS_TRAP_DELAYED_EXILE_HANDLER_ID,
    NEMESIS_TRAP_DELAYED_EXILE_OP,
    NEMESIS_TRAP_NAME,
    NEMESIS_TRAP_RESOLVE_CAPABILITY,
    NEMESIS_TRAP_RESOLVE_HANDLER_ID,
    NEMESIS_TRAP_RESOLVE_OP,
    POLLEN_LULLABY_CAPABILITY,
    POLLEN_LULLABY_HANDLER_ID,
    POLLEN_LULLABY_NAME,
    POLLEN_LULLABY_OP,
    NemesisTrapAltCostIntent,
    NemesisTrapDelayedExileIntent,
    NemesisTrapResolveIntent,
    PollenLullabyIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    _in_game_opponents,
    _resolve_state,
    legal_targets_for_nemesis_trap,
)
from .model import (
    AutoContinue,
    ObjectChoice,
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
    actor = str(effect.get("_actor") or effect.get("player") or getattr(context, "actor", "") or "")
    if actor == "$controller":
        return str(getattr(context, "actor", "") or "")
    return actor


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
            "target_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_attacker_refs(effect: Mapping[str, Any]) -> tuple[str, ...]:
    raw = effect.get("attacker_refs")
    if isinstance(raw, (list, tuple, set, frozenset)):
        return tuple(str(r) for r in raw if r)
    return ()


# ---------------------------------------------------------------------------
# 1. Nemesis Trap — alternative cost {B}{B}
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NemesisTrapAltCostChoiceHandler:
    operation: str = NEMESIS_TRAP_ALT_COST_OP
    handler_id: str = NEMESIS_TRAP_ALT_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "cost.alternative_white_attacking"
    rule_references: tuple[str, ...] = ("118.9", "601.2b", "601.2f")
    capability_dependencies: tuple[str, ...] = (NEMESIS_TRAP_ALT_COST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_59_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "attacker_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "controller")
    mutation_path: tuple[str, ...] = ("events",)
    replay_fixture: str = "nemesis_trap_alt_cost"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_179",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_59_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_59_version for Nemesis Trap alt cost")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        attacker_refs = _extract_attacker_refs(effect)
        turn_seq = _current_turn_sequence(context)
        intent = NemesisTrapAltCostIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            attacker_refs=attacker_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="nemesis_trap_alt_cost_check",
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
        attacker_refs = _extract_attacker_refs(effect)
        turn_seq = _current_turn_sequence(context)
        intent = NemesisTrapAltCostIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            attacker_refs=attacker_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Nemesis Trap — spell resolution
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NemesisTrapResolveChoiceHandler:
    operation: str = NEMESIS_TRAP_RESOLVE_OP
    handler_id: str = NEMESIS_TRAP_RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_attacker_copy_delayed_exile"
    rule_references: tuple[str, ...] = (
        "115.1",
        "400.7",
        "603.7",
        "608.2b",
        "707.2",
        "707.7",
    )
    capability_dependencies: tuple[str, ...] = (NEMESIS_TRAP_RESOLVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_59_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "target_ref",
        "target_object_id",
        "attacker_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "cards", "players.stats")
    replay_fixture: str = "nemesis_trap_resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_179",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_59_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_59_version for Nemesis Trap resolve")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        attacker_refs = _extract_attacker_refs(effect)
        turn_seq = _current_turn_sequence(context)

        if "target_ref" in effect or "target_object_id" in effect:
            target_ref = str(effect.get("target_ref") or "") or None
            target_oid = str(effect.get("target_object_id") or "") or None
            if target_ref and not target_oid:
                card = _card_by_object_id_or_ref(context, target_ref)
                if card is not None:
                    target_oid = str(getattr(card, "object_id", "") or "") or None
            elif target_oid and not target_ref:
                card = _card_by_object_id_or_ref(context, target_oid)
                if card is not None:
                    target_ref = str(getattr(card, "ref", "") or "") or None
            intent = NemesisTrapResolveIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                target_object_id=target_oid,
                attacker_refs=attacker_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        legal = legal_targets_for_nemesis_trap(
            context,
            actor,
            attacker_refs=attacker_refs or None,
        )
        if not legal:
            intent = NemesisTrapResolveIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=None,
                target_object_id=None,
                attacker_refs=attacker_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_attacking_creatures",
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
            prompt=f"Choose target attacking creature for {NEMESIS_TRAP_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": NEMESIS_TRAP_NAME,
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
                    "op": NEMESIS_TRAP_RESOLVE_OP,
                    "p2_b4_59_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "attacker_refs": attacker_refs,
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
        attacker_refs = _extract_attacker_refs(effect)
        turn_seq = _current_turn_sequence(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        legal = legal_targets_for_nemesis_trap(
            context,
            actor,
            attacker_refs=attacker_refs or None,
        )
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal attacking creature target for {NEMESIS_TRAP_NAME}: {target_ref}"
            )
        card = _card_by_object_id_or_ref(context, target_ref)
        target_oid = str(getattr(card, "object_id", "") or "") if card is not None else None
        intent = NemesisTrapResolveIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            target_object_id=target_oid,
            attacker_refs=attacker_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Nemesis Trap — delayed end-step exile trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NemesisTrapDelayedExileChoiceHandler:
    operation: str = NEMESIS_TRAP_DELAYED_EXILE_OP
    handler_id: str = NEMESIS_TRAP_DELAYED_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed_exile_token_end_step"
    rule_references: tuple[str, ...] = ("400.7", "603.7")
    capability_dependencies: tuple[str, ...] = (NEMESIS_TRAP_RESOLVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_59_version",
        "_actor",
        "_source_object_id",
        "token_object_id",
        "token_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("token_ref", "controller")
    mutation_path: tuple[str, ...] = ("cards.zone", "players.stats")
    replay_fixture: str = "nemesis_trap_delayed_exile"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_179",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_59_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_59_version for Nemesis Trap delayed exile"
            )
        actor = _resolve_actor(effect, context)
        source_oid, _source_ref = _resolve_source_ids(effect, context)
        token_oid = str(effect.get("token_object_id") or "")
        token_ref = str(effect.get("token_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = NemesisTrapDelayedExileIntent(
            controller=actor,
            token_object_id=token_oid,
            token_ref=token_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="nemesis_trap_delayed_exile_trigger",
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
        source_oid, _source_ref = _resolve_source_ids(effect, context)
        token_oid = str(effect.get("token_object_id") or "")
        token_ref = str(effect.get("token_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = NemesisTrapDelayedExileIntent(
            controller=actor,
            token_object_id=token_oid,
            token_ref=token_ref,
            source_object_id=source_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. Pollen Lullaby — fog + clash + conditional untap lock
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PollenLullabyChoiceHandler:
    operation: str = POLLEN_LULLABY_OP
    handler_id: str = POLLEN_LULLABY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.fog_clash_untap_lock"
    rule_references: tuple[str, ...] = (
        "400.7",
        "502.3",
        "611.2b",
        "615.1",
        "615.7",
        "701.23",
    )
    capability_dependencies: tuple[str, ...] = (POLLEN_LULLABY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_59_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "opponent_seat",
        "controller_placement",
        "opponent_placement",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "opponent_seat",
    )
    mutation_path: tuple[str, ...] = ("players.stats", "players.zones", "annotations")
    replay_fixture: str = "pollen_lullaby_resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_179",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_59_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_59_version for {POLLEN_LULLABY_NAME}")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        state = _resolve_state(context)
        opps = _in_game_opponents(state, actor)
        opponent_seat = str(effect.get("opponent_seat") or "")
        if opponent_seat and opps and opponent_seat not in opps:
            raise SemanticChoiceError(
                f"Illegal clash opponent for {POLLEN_LULLABY_NAME}: {opponent_seat}"
            )
        if not opponent_seat and opps:
            opponent_seat = opps[0]
        ctrl_placement = str(effect.get("controller_placement") or "top")
        opp_placement = str(effect.get("opponent_placement") or "top")
        turn_seq = _current_turn_sequence(context)
        intent = PollenLullabyIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            opponent_seat=opponent_seat,
            controller_placement=ctrl_placement,
            opponent_placement=opp_placement,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="pollen_lullaby_resolve",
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
        state = _resolve_state(context)
        opps = _in_game_opponents(state, actor)
        opponent_seat = str(effect.get("opponent_seat") or (opps[0] if opps else ""))
        ctrl_placement = str(effect.get("controller_placement") or "top")
        opp_placement = str(effect.get("opponent_placement") or "top")
        if isinstance(response, Mapping):
            if response.get("opponent_seat"):
                opponent_seat = str(response["opponent_seat"])
            if response.get("controller_placement"):
                ctrl_placement = str(response["controller_placement"])
            if response.get("opponent_placement"):
                opp_placement = str(response["opponent_placement"])
        turn_seq = _current_turn_sequence(context)
        intent = PollenLullabyIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            opponent_seat=opponent_seat,
            controller_placement=ctrl_placement,
            opponent_placement=opp_placement,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B4_59_CHOICE_HANDLERS = (
    NemesisTrapAltCostChoiceHandler(),
    NemesisTrapResolveChoiceHandler(),
    NemesisTrapDelayedExileChoiceHandler(),
    PollenLullabyChoiceHandler(),
)

__all__ = [
    "NemesisTrapAltCostChoiceHandler",
    "NemesisTrapDelayedExileChoiceHandler",
    "NemesisTrapResolveChoiceHandler",
    "PollenLullabyChoiceHandler",
    "P2_B4_59_CHOICE_HANDLERS",
]
