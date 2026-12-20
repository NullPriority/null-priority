"""Stage B semantic choice handlers for P2 Bundle ``p2-b2-32`` (``p2-sb-47``).

Handlers:
1. ``Vault87Ch2ChoiceHandler``: choose target creature you control for Vault 87:
   Forced Evolution chapter II (shroud excluded; hexproof allowed on own creatures).
2. ``ConcoctReanimateChoiceHandler``: choose a creature card from your graveyard to
   return to the battlefield (queried during ``prepare``, AFTER ``surveil 3`` commits,
   so a creature card just surveilled into the graveyard is legally selectable).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_32_runtime import (
    CONCOCT_FACE_NAME,
    CONCOCT_REANIMATE_HANDLER_ID,
    CONCOCT_REANIMATE_OP,
    CONCOCT_RUNTIME_DEPS,
    ConcoctReanimateIntent,
    VAULT_87_CH2_HANDLER_ID,
    VAULT_87_CH2_OP,
    VAULT_87_CH2_RUNTIME_DEPS,
    VAULT_87_NAME,
    Vault87Ch2Intent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _eligible_vault_87_ch2_targets(query: Any, controller: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",), controller=controller):
        types = {str(t).casefold() for t in row.types}
        if "creature" not in types:
            continue
        keywords = {str(k).casefold() for k in getattr(row, "keywords", ())}
        if "shroud" in keywords:
            continue
        rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


def _eligible_concoct_candidates(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("graveyard",), owner=player):
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class Vault87Ch2ChoiceHandler:
    operation: str = VAULT_87_CH2_OP
    handler_id: str = VAULT_87_CH2_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.1d", "122.1a", "205.1b", "613.1d", "715.3b")
    capability_dependencies: tuple[str, ...] = VAULT_87_CH2_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_32_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "Vault87Ch2Intent (+1/+1 counter via prepare/commit_prepared_counter_placements + Layer 4 Mutant subtype)",
    )
    replay_fixture: str = "vault-87-ch2"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_47",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Vault 87 chapter II effect is malformed")
        candidates = _eligible_vault_87_ch2_targets(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No legal creature you control to target for Vault 87 chapter II.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Target a creature you control to get a +1/+1 counter "
                    "and become a Mutant in addition to its other types."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Vault 87 chapter II continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one creature you control")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Vault 87 chapter II target")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if row is None or row.controller != player or row.logical_object_id != expected_logical:
            return SemanticChoiceCompletion()
        types = {str(t).casefold() for t in row.types}
        keywords = {str(k).casefold() for k in getattr(row, "keywords", ())}
        if "creature" not in types or "shroud" in keywords:
            return SemanticChoiceCompletion()
        intent = Vault87Ch2Intent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=ref,
            expected_logical_object_id=expected_logical,
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else VAULT_87_NAME
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class ConcoctReanimateChoiceHandler:
    operation: str = CONCOCT_REANIMATE_OP
    handler_id: str = CONCOCT_REANIMATE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2c", "608.2g", "701.25a", "709.3a")
    capability_dependencies: tuple[str, ...] = CONCOCT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_32_version",
        "player",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent (graveyard -> battlefield, untapped)",)
    replay_fixture: str = "connive-concoct-concoct"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_47",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Concoct reanimate effect is malformed")
        candidates = _eligible_concoct_candidates(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No creature card in your graveyard to return.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Return a creature card from your graveyard to the battlefield.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("graveyard",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Concoct reanimate continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one creature card from your graveyard")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Concoct reanimation choice")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("graveyard",))
        if (
            row is None
            or row.owner != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
        ):
            return SemanticChoiceCompletion()
        intent = ConcoctReanimateIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else CONCOCT_FACE_NAME
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_32_CHOICE_HANDLERS = (
    Vault87Ch2ChoiceHandler(),
    ConcoctReanimateChoiceHandler(),
)

__all__ = [
    "ConcoctReanimateChoiceHandler",
    "P2_B2_32_CHOICE_HANDLERS",
    "Vault87Ch2ChoiceHandler",
]
