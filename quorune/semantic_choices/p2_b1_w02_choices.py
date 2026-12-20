"""Stage B semantic choice handlers for Havoc Eater and Fathom Fleet Captain."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..rules.p2_b1_w02 import (
    FATHOM_CAPTAIN_ATTACK_HANDLER_ID,
    FATHOM_CAPTAIN_ATTACK_OP,
    FATHOM_CAPTAIN_RUNTIME_DEPS,
    FATHOM_CAPTAIN_TOKEN_OP,
    HAVOC_EATER_ETB_HANDLER_ID,
    HAVOC_EATER_ETB_OP,
    HAVOC_EATER_RUNTIME_DEPS,
)
from ..semantic_runtime.intents import PayManaCostIntent
from ..semantic_runtime.p2_b1_w02_runtime import HavocEaterEtbIntent
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _is_creature_row(row: Any) -> bool:
    return "creature" in {str(t).casefold() for t in row.types}


def _is_pirate_row(row: Any) -> bool:
    return "pirate" in {str(s).casefold() for s in row.subtypes}


def _is_targetable_by(row: Any, actor: str) -> bool:
    keywords = {str(k).casefold() for k in row.keywords}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and row.controller != actor:
        return False
    return True


def _eligible_havoc_eater_targets(
    query: Any,
    actor: str,
    opponents: tuple[str, ...],
) -> tuple[FrozenMap, dict[str, list[str]]]:
    opp_set = set(opponents)
    # ref -> (controller, logical_object_id)
    candidates: dict[str, tuple[str, str]] = {}
    by_opponent: dict[str, list[str]] = {opp: [] for opp in opponents}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or not _is_creature_row(row):
            continue
        if row.controller not in opp_set:
            continue
        if not _is_targetable_by(row, actor):
            continue
        candidates[row.ref] = (row.controller, row.logical_object_id)
        by_opponent[row.controller].append(row.ref)
    for opp in by_opponent:
        by_opponent[opp].sort()
    return FrozenMap(candidates), by_opponent


@dataclass(frozen=True, slots=True)
class HavocEaterEtbChoiceHandler:
    operation: str = HAVOC_EATER_ETB_OP
    handler_id: str = HAVOC_EATER_ETB_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.1b", "603.2", "701.38")
    capability_dependencies: tuple[str, ...] = HAVOC_EATER_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w02_version",
        "player",
        "source_ref",
        "source_object_id",
        "source_logical_object_id",
        "opponents",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "opponents",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("HavocEaterEtbIntent",)
    replay_fixture: str = "havoc-eater"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_05",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        raw_opponents = effect.get("opponents")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(raw_opponents, (list, tuple))
        ):
            raise SemanticChoiceError("Havoc Eater ETB effect is malformed")
        opponents = tuple(
            opp for opp in dict.fromkeys(raw_opponents) if isinstance(opp, str) and opp != player and opp in context.query.active_seats
        )
        candidates, by_opponent = _eligible_havoc_eater_targets(context.query, player, opponents)
        opponents_with_targets = [opp for opp in opponents if by_opponent.get(opp)]
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No opponent controls a legal target creature to goad.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "For each opponent, goad up to one target creature that opponent controls. "
                    "Put X +1/+1 counters on Havoc Eater, where X is the total power of creatures goaded this way."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=0,
                    maximum=len(opponents_with_targets),
                    optional=True,
                ),
                public_context=FrozenMap(
                    {
                        "opponents": list(opponents),
                        "targets_by_opponent": {opp: list(refs) for opp, refs in by_opponent.items() if refs},
                    }
                ),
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
        if type(player) is not str or player not in query.active_seats or not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Havoc Eater ETB continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)):
            raise SemanticChoiceError("Selected Havoc Eater targets must be a sequence of card refs")
        seen_refs: set[str] = set()
        seen_opponents: set[str] = set()
        targets: list[tuple[str, str, str]] = []
        for ref in selected:
            if type(ref) is not str or not ref:
                raise SemanticChoiceError("Every selected target must be a nonempty ref string")
            if ref in seen_refs:
                raise SemanticChoiceError(f"Duplicate target {ref!r}")
            seen_refs.add(ref)
            if ref not in candidates:
                raise SemanticChoiceError(f"Target {ref!r} is not a legal Havoc Eater target")
            opp, expected_logical = candidates[ref]
            if opp in seen_opponents:
                raise SemanticChoiceError(f"Havoc Eater allows at most one target creature for opponent {opp!r}")
            seen_opponents.add(opp)
            row = query.object(ref, zones=("battlefield",))
            if (
                row is None
                or row.phased_out
                or row.controller != opp
                or row.logical_object_id != expected_logical
                or not _is_creature_row(row)
                or not _is_targetable_by(row, player)
            ):
                continue
            targets.append((opp, ref, expected_logical))
        intent = HavocEaterEtbIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=effect.get("source_object_id"),
            source_logical_object_id=effect.get("source_logical_object_id"),
            targets=tuple(targets),
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Havoc Eater"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# Fathom Fleet Captain — intervening-if + optional pay {2} once
# ---------------------------------------------------------------------------

_FATHOM_PRICE = {"GENERIC": 2}


def _controls_another_nontoken_pirate(query: Any, player: str, source_object_id: str | None) -> bool:
    for row in query.objects(zones=("battlefield",), controller=player):
        if row.phased_out or row.token:
            continue
        if source_object_id is not None and row.object_id == source_object_id:
            continue
        if _is_pirate_row(row):
            return True
    return False


@dataclass(frozen=True, slots=True)
class FathomFleetCaptainAttackChoiceHandler:
    operation: str = FATHOM_CAPTAIN_ATTACK_OP
    handler_id: str = FATHOM_CAPTAIN_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.4", "508.1", "702.111")
    capability_dependencies: tuple[str, ...] = FATHOM_CAPTAIN_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_w02_version",
        "player",
        "source_ref",
        "source_object_id",
        "cost",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "payable")
    mutation_path: tuple[str, ...] = ("PayManaCostIntent", FATHOM_CAPTAIN_TOKEN_OP)
    replay_fixture: str = "fathom-fleet-captain"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_05",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_object_id = effect.get("source_object_id")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Fathom Fleet Captain attack effect is malformed")
        # CR 603.4 / Scryfall Ruling 39165: re-check intervening-if on resolution.
        if not _controls_another_nontoken_pirate(context.query, player, source_object_id):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Intervening-if condition not met: you no longer control another nontoken Pirate.",
                ),
            )
        payable = context.query.cost_is_affordable(player, _FATHOM_PRICE)
        choice = ScalarChoice("pay", legal_values=(False, True) if payable else (False,), value_type="boolean")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Pay {2} to create a 2/2 black Pirate creature token with menace?",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "stack": context.stack_ref,
                        "operation": FATHOM_CAPTAIN_ATTACK_OP,
                        "payment_kind": "mana",
                        "cost": {"GENERIC": 2},
                        "payable": payable,
                    }
                ),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        source_object_id = effect.get("source_object_id")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Fathom Fleet Captain continuation is invalid")
        pay = response.get("pay")
        if type(pay) is not bool:
            raise SemanticChoiceError("Choose whether to pay {2} (boolean)")
        if not pay:
            return SemanticChoiceCompletion()
        if not _controls_another_nontoken_pirate(query, player, source_object_id):
            return SemanticChoiceCompletion()
        if not query.cost_is_affordable(player, _FATHOM_PRICE):
            raise SemanticChoiceError("Mana {2} is unavailable to pay for Fathom Fleet Captain")
        pay_intent = PayManaCostIntent(
            actor=player,
            player=player,
            requirements=FrozenMap(_FATHOM_PRICE),
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Fathom Fleet Captain"
            ),
            event_code="optional_cost.paid",
            message=f"{player} paid {{2}} for Fathom Fleet Captain.",
            details=FrozenMap({"stack": continuation.stack_ref, "cost": _FATHOM_PRICE}),
        )
        token_effect = FrozenMap({"op": FATHOM_CAPTAIN_TOKEN_OP, "p2_b1_w02_version": 1, "player": player})
        return SemanticChoiceCompletion(intents=(pay_intent,), prepend_effects=(token_effect,))


__all__ = [
    "FathomFleetCaptainAttackChoiceHandler",
    "HavocEaterEtbChoiceHandler",
]
